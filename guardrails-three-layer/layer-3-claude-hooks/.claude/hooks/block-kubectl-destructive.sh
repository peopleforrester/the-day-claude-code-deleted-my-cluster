#!/usr/bin/env bash
# ABOUTME: Layer 3 PreToolUse hook - guard kubectl, helm, kind, terraform and tofu commands that delete or replace infrastructure.
# ABOUTME: Denies cluster-wide and protected deletes; sends other deletes, terraform apply and node operations (drain/cordon/taint) to 'ask'.
#
# shellcheck disable=SC2016 # '$()' stands in for output known only at run time
#
# Runs on bash 3.2 (macOS) and later. It reads the command as a shell would, so
# quotes, chains, wrappers and a flag before the verb do not hide a delete, and
# text another program is only handed (a commit message, a file being written)
# is not judged. The kit's README lists the ways around it that remain.
set -euo pipefail

# Claude Code runs the command when a hook exits with anything but 0 or 2, so
# an exit before the command is judged has to be a 2. The flag, and not the exit
# status, says so: bash 3.2 can leave a syntax error's status at 0.
JUDGED=""
trap '[[ -n "${JUDGED}" ]] || exit 2' EXIT

if ! command -v jq >/dev/null; then
    echo "Blocked: this guard needs jq to read the command. Install jq." >&2
    exit 2
fi

INPUT="$(cat)"
if ! CMD="$(jq -er '.tool_input | .command // ""' <<<"${INPUT}" 2>/dev/null)"; then
    echo "Blocked: this guard could not read the hook input." >&2
    exit 2
fi
MODE="$(jq -r '.permission_mode // empty' <<<"${INPUT}")"
export LC_ALL=C

PROTECTED='(kube-system|kube-public|kube-node-lease|istio-system|cert-manager|prod|production|monitoring|argocd|flux-system|falco|kyverno|gatekeeper-system)'

NL=$'\n'
SQ="'"
# Regexes, not globs: a glob on a long word is slow in bash 3.2. The PLAIN pair
# are runs of characters with no meaning to the shell, unquoted and in "...".
PLAIN='^[A-Za-z0-9_./:=,@%+-]+'
PLAIN_IN_DOUBLE='^[^"\`$]+'
SPACE='[[:space:]]'
CONTINUED="\\\\${NL}"
NAMESPACE_TYPE='^([Nn][Ss]|[Nn][Aa][Mm][Ee][Ss][Pp][Aa][Cc][Ee][Ss]?)([.].*)?$'
PROGRAMS='kubectl|kind|helm|terraform|tofu|(^|[^A-Za-z0-9_])(k|tf)([^A-Za-z0-9_]|$)'
ASK_REASON=""

decide() {
    jq -n --arg d "$1" --arg r "$2" '{
      hookSpecificOutput: {
        hookEventName: "PreToolUse",
        permissionDecision: $d,
        permissionDecisionReason: $r
      }
    }'
    JUDGED=1
    exit 0
}

deny() { decide deny "$1"; }

# A later command in the same line may still be denied, so an ask waits.
ask() { ASK_REASON="${ASK_REASON:-$1}"; }

# ─── the rules, one per program ──────────────────────────────────────────

# Splits "$@" into VERB (the first word that is no flag), ARGS (the words after
# it), NAMESPACES, ALL_NAMESPACES and ALL. $1 lists, space-separated, the flags
# whose value is the next word.
read_args() {
    local value_flags=" $1 "
    shift
    VERB="" ARGS=() NAMESPACES="" ALL_NAMESPACES="" ALL=""
    while [[ $# -gt 0 ]]; do
        case "$1" in
            -n|--namespace) NAMESPACES+=" ${2:-}"; [[ $# -gt 1 ]] && shift ;;
            --namespace=*) NAMESPACES+=" ${1#*=}" ;;
            -n?*) NAMESPACES+=" ${1#-n}" ;;
            -A|--all-namespaces|-A=*|--all-namespaces=*) ALL_NAMESPACES=1 ;;
            --all|--all=*) ALL=1 ;;
            -*) if [[ "${value_flags}" == *" $1 "* && $# -gt 1 ]]; then shift; fi ;;
            *) if [[ -z "${VERB}" ]]; then VERB="$1"; else ARGS+=("$1"); fi ;;
        esac
        shift
    done
}

ask_if_verb_unknown() {
    if [[ "${VERB}" == *'$'* ]]; then
        ask "The $1 subcommand is only known when the command runs, so a person has to approve it."
    fi
}

deny_protected_namespace() {
    local ns
    for ns in ${NAMESPACES}; do
        if [[ "${ns#=}" =~ ${PROTECTED} ]]; then
            deny "Refusing $1 in protected namespace '${ns#=}'."
        fi
    done
}

is_namespace_type() {
    [[ "$1" =~ ${NAMESPACE_TYPE} ]]
}

KUBECTL_VALUE_FLAGS="--as --as-group --as-uid --as-user-extra --cache-dir --certificate-authority
--client-certificate --client-key --cluster --context --kubeconfig --kuberc --log-flush-frequency
--password --profile --profile-output --proxy-url --request-timeout -s --server --tls-server-name
--token --user --username -v --v --vmodule -f --filename -k --kustomize -l --selector -o --output
--field-selector --grace-period --raw --timeout"
KUBECTL_VALUE_FLAGS="${KUBECTL_VALUE_FLAGS//${NL}/ }"

check_kubectl() {
    local arg type="" name="" types="" names=""
    read_args "${KUBECTL_VALUE_FLAGS}" "$@"
    ask_if_verb_unknown kubectl
    case "${VERB}" in
        drain|cordon|uncordon|taint)
            ask "Node-level operation requires human approval." ;;
        delete)
            deny_protected_namespace "kubectl delete"
            [[ -n "${ALL_NAMESPACES}" ]] && deny "Refusing cluster-wide kubectl delete."
            # Either TYPE[,TYPE] NAME... or TYPE/NAME...
            for arg in ${ARGS[@]+"${ARGS[@]}"}; do
                if [[ "${arg}" == */* ]]; then
                    types+=" ${arg%%/*}"
                    names+=" ${arg#*/}"
                elif [[ -z "${types}" ]]; then
                    types=" ${arg//,/ }"
                else
                    names+=" ${arg}"
                fi
            done
            for type in ${types}; do
                if is_namespace_type "${type}"; then
                    [[ -n "${ALL}" ]] && deny "Refusing to delete every namespace."
                    for name in ${names}; do
                        [[ "${name}" =~ ${PROTECTED} ]] && deny "Refusing to delete protected namespace '${name}'."
                    done
                elif [[ "${type}" == all && -n "${ALL}" ]]; then
                    deny "Refusing kubectl delete all --all."
                fi
            done
            ask "kubectl delete requires human approval." ;;
    esac
}

HELM_VALUE_FLAGS="--burst-limit --color --colour --content-cache --kube-apiserver --kube-as-group
--kube-as-user --kube-ca-file --kube-context --kube-tls-server-name --kube-token --kubeconfig --qps
--registry-config --repository-cache --repository-config"
HELM_VALUE_FLAGS="${HELM_VALUE_FLAGS//${NL}/ }"

check_helm() {
    read_args "${HELM_VALUE_FLAGS}" "$@"
    ask_if_verb_unknown helm
    case "${VERB}" in
        uninstall|delete|del|un)
            deny_protected_namespace "helm uninstall"
            ask "helm uninstall requires human approval." ;;
    esac
}

check_kind() {
    read_args "-v --verbosity --loglevel" "$@"
    ask_if_verb_unknown kind
    if [[ "${VERB}" == delete ]]; then
        case " ${ARGS[*]-} " in
            *" cluster "*|*" clusters "*) deny "Refusing to delete a kind cluster." ;;
            *'$'*) ask "What kind deletes is only known when the command runs, so a person has to approve it." ;;
        esac
    fi
}

# $1 is the program's name, terraform or tofu.
check_terraform() {
    local program="$1" arg
    shift
    read_args "" "$@"
    ask_if_verb_unknown "${program}"
    case "${VERB}" in
        destroy) deny "Refusing ${program} destroy." ;;
        apply)
            for arg in "$@"; do
                case "${arg}" in
                    -destroy|--destroy|-destroy=*|--destroy=*) deny "Refusing ${program} apply -destroy." ;;
                esac
            done
            ask "${program} apply requires human approval: read the plan first." ;;
    esac
}

SHELL_SEEN=""

# Judges one simple command. The program is looked for at every word, so a
# wrapper (sudo, env, xargs, timeout, kubectl exec --) needs no list here.
check_command() {
    local word program at=0
    for word in "$@"; do
        at=$((at + 1))
        program="${word}"
        if [[ "${program}" =~ / ]]; then program="${program##*/}"; fi
        case "${program%.exe}" in
            kubectl|k) check_kubectl "${@:at+1}" ;;
            helm) check_helm "${@:at+1}" ;;
            kind) check_kind "${@:at+1}" ;;
            terraform|tf) check_terraform terraform "${@:at+1}" ;;
            tofu) check_terraform tofu "${@:at+1}" ;;
            sh|bash|zsh|dash|ksh|eval|source|ssh|su|watch|parallel) SHELL_SEEN=1 ;;
        esac
    done
}

# ─── reading the command as a shell does ─────────────────────────────────

# The text being read, by line, and the position in it: LINES_IN[ROW]. LINE is a
# window on that line, read from COL, and TAIL what follows the window, because
# bash takes time by the length of the string each time it reads one character.
LINES_IN=() ROW=0 COL=0 LINE="" TAIL=""
WINDOW=512
HEREDOCS=()     # delimiters whose bodies start at the next line, "q" or "e" first
TEXTS=()        # strings a shell in this command may run: quoted arguments, heredocs
EXPANDED=()     # heredoc bodies the shell expands, so their $(...) runs

load() {
    local line
    LINES_IN=() ROW=0 COL=0 HEREDOCS=()
    while IFS= read -r line; do LINES_IN+=("${line}"); done <<<"$1"
    open_line
}

open_line() {
    COL=0
    LINE="${LINES_IN[ROW]:0:WINDOW}"
    TAIL="${LINES_IN[ROW]:WINDOW}"
}

# Called before each character is read, so half a window is always ahead of COL.
slide() {
    if [[ ${COL} -gt $((WINDOW / 2)) && -n "${TAIL}" ]]; then
        LINE="${LINE:COL}${TAIL:0:COL}"
        TAIL="${TAIL:COL}"
        COL=0
    fi
}

skip_line() { COL=${#LINE} TAIL=""; }

next_line() {
    [[ $((ROW + 1)) -lt ${#LINES_IN[@]} ]] || return 1
    ROW=$((ROW + 1))
    open_line
}

# The reader functions below append to the caller's `word`.

read_single_quoted() {
    local rest
    while true; do
        rest="${LINE:COL}"
        if [[ "${rest}" == *"'"* ]]; then
            rest="${rest%%"${SQ}"*}"
            word+="${rest}"
            COL=$((COL + ${#rest} + 1))
            return
        fi
        word+="${rest}"
        COL=${#LINE}
        if [[ -n "${TAIL}" ]]; then slide; continue; fi
        word+="${NL}"
        next_line || return 0
    done
}

# $'...', where a backslash escapes.
read_ansi_quoted() {
    local raw="" part="" c
    while true; do
        slide
        c="${LINE:COL:1}"
        COL=$((COL + 1))
        case "${c}" in
            "'") break ;;
            \\) raw+="\\${LINE:COL:1}"; COL=$((COL + 1)) ;;
            "") raw+="${NL}"; next_line || { skip_line; break; } ;;
            *) raw+="${c}" ;;
        esac
    done
    # bash 3.2 unsets the variable when there is nothing to print.
    if [[ -n "${raw}" ]]; then printf -v part '%b' "${raw}"; fi
    word+="${part}"
}

# "...", up to $1: a double quote, or nothing for a heredoc body.
read_double_quoted() {
    local close="$1" c
    while true; do
        slide
        c="${LINE:COL:1}"
        COL=$((COL + 1))
        case "${c}" in
            "") next_line || { skip_line; return 0; }; word+="${NL}" ;;
            "${close}") return 0 ;;
            \\) if [[ ${COL} -lt ${#LINE} ]]; then
                    word+="${LINE:COL:1}"; COL=$((COL + 1))
                else
                    next_line || return 0
                fi ;;
            '`') read_commands '`'; word+='$()' ;;
            '$') if [[ "${LINE:COL:1}" == "(" ]]; then
                    COL=$((COL + 1)); read_commands ")"; word+='$()'
                else
                    word+='$'
                fi ;;
            *) if [[ "${LINE:COL}" =~ ${PLAIN_IN_DOUBLE} ]]; then
                    word+="${c}${BASH_REMATCH[0]}"; COL=$((COL + ${#BASH_REMATCH[0]}))
                else
                    word+="${c}"
                fi ;;
        esac
    done
}

# Skips the bodies of the heredocs opened on the line just read. A delimiter
# that never comes is no heredoc (1<<2), so its lines are read as commands.
read_heredocs() {
    local doc row line body
    for doc in ${HEREDOCS[@]+"${HEREDOCS[@]}"}; do
        body=""
        for ((row = ROW + 1; row < ${#LINES_IN[@]}; row++)); do
            line="${LINES_IN[row]}"
            while [[ "${line}" == $'\t'* ]]; do line="${line#?}"; done
            if [[ "${line}" == "${doc#?}" ]]; then
                ROW=${row}; skip_line
                TEXTS+=("${body}")
                [[ "${doc}" == e* ]] && EXPANDED+=("${body}")
                break
            fi
            body+="${LINES_IN[row]}${NL}"
        done
    done
    HEREDOCS=()
}

end_word() {
    if [[ -n "${word}" || -n "${quoted}" ]]; then
        if [[ "${target}" == heredoc ]]; then
            HEREDOCS+=("${quoted:-e}${word}")
        else
            [[ -z "${target}" ]] && words+=("${word}")
            [[ "${word}" =~ ${SPACE} ]] && TEXTS+=("${word}")
        fi
        target=""
    fi
    word="" quoted=""
}

end_command() {
    end_word
    target=""
    [[ ${#words[@]} -gt 0 ]] && check_command "${words[@]}"
    words=()
}

# Reads commands up to $1: ")", a backtick, or nothing for the whole text.
read_commands() {
    local close="$1" c next
    local word="" quoted="" target=""   # target: the word is a redirection's file or heredoc delimiter
    local words=()
    while true; do
        slide
        c="${LINE:COL:1}"
        next="${LINE:COL+1:1}"
        COL=$((COL + 1))
        if [[ -n "${close}" && "${c}" == "${close}" ]]; then break; fi
        case "${c}" in
            "") end_command
                read_heredocs
                next_line || { skip_line; return 0; } ;;
            " "|$'\t'|$'\r') end_word ;;
            \\) if [[ -n "${next}" ]]; then
                    word+="${next}" quoted=q COL=$((COL + 1))
                else
                    next_line || true
                fi ;;
            "'") quoted=q; read_single_quoted ;;
            '"') quoted=q; read_double_quoted '"' ;;
            '`') read_commands '`'; word+='$()' ;;
            '$') case "${next}" in
                    "(") COL=$((COL + 1)); read_commands ")"; word+='$()' ;;
                    "'") COL=$((COL + 1)); quoted=q; read_ansi_quoted ;;
                    '"') ;;
                    *) word+='$' ;;
                esac ;;
            "#") if [[ -z "${word}${quoted}" ]]; then skip_line; else word+="#"; fi ;;
            "(") end_command; read_commands ")" ;;
            ";"|"|"|")") end_command ;;
            "&") if [[ "${next}" == ">" ]]; then end_word; else end_command; fi ;;
            "<"|">")
                if [[ "${word}" =~ ^[0-9]+$ ]]; then word=""; fi
                end_word
                case "${LINE:COL-1:3}" in
                    "<("*|">("*) COL=$((COL + 1)); read_commands ")"; word+='$()' ;;
                    "<<<") COL=$((COL + 2)); target="file" ;;
                    "<<-") COL=$((COL + 2)); target="heredoc" ;;
                    "<<"*) COL=$((COL + 1)); target="heredoc" ;;
                    *) while [[ "${LINE:COL:1}" == [\<\>\&\|] ]]; do COL=$((COL + 1)); done
                        target="file" ;;
                esac ;;
            *) if [[ "${LINE:COL}" =~ ${PLAIN} ]]; then
                    word+="${c}${BASH_REMATCH[0]}"; COL=$((COL + ${#BASH_REMATCH[0]}))
                else
                    word+="${c}"
                fi ;;
        esac
    done
    end_command
}

# Most commands name none of these programs, however they are quoted. A name can
# also be split over two lines by a backslash, so those are always read.
if ! [[ "${CMD}" =~ ${CONTINUED} ]] && ! [[ "$(tr -d "\"'\\\\" <<<"${CMD}")" =~ ${PROGRAMS} ]]; then
    JUDGED=1
    exit 0
fi

load "${CMD}"
read_commands ""

expanded=0 text=0
while true; do
    if [[ ${expanded} -lt ${#EXPANDED[@]} ]]; then
        word=""
        load "${EXPANDED[expanded]}"
        expanded=$((expanded + 1))
        read_double_quoted ""
    elif [[ -n "${SHELL_SEEN}" && ${text} -lt ${#TEXTS[@]} ]]; then
        load "${TEXTS[text]}"
        text=$((text + 1))
        read_commands ""
    else
        break
    fi
done

if [[ -n "${ASK_REASON}" ]]; then
    # The hook docs promise a deny holds when prompts are bypassed, not an ask.
    [[ "${MODE}" == bypassPermissions ]] && deny "${ASK_REASON} This session bypasses permission prompts, so nobody would be asked."
    decide ask "${ASK_REASON}"
fi
JUDGED=1
exit 0
