#!/usr/bin/env bash
# ABOUTME: Layer 3 PreToolUse hook - stop destructive kubectl, helm, kind, terraform and tofu commands.
# ABOUTME: Whole clusters, sweeping deletes and protected namespaces are denied; narrower changes ask a person.

# It splits the command the way a shell would (quotes, pipes, comments, $(...),
# heredocs), finds each tool wherever it sits in a simple command (after sudo,
# env, xargs or `then`), and reads that tool's first word that is neither a flag
# nor a flag's value. `kubectl --context kind-lab delete ns kube-system` and
# `kubectl delete ns kube-system` therefore reach the same rule.
#
# It runs on bash 3.2 (macOS), which rejects an empty "${array[@]}" under
# `set -u`. `set -e` is off as well: a stray non-zero status would exit 1, which
# Claude Code treats as a non-blocking error and runs the command.
set -o pipefail
export LC_ALL=C

# Anything but a clean exit blocks the call (exit 2) instead of letting it run.
trap 'rc=$?; if [[ ${rc} -ne 0 ]]; then echo "Layer 3 hook could not check this command (is jq installed?), so it is blocked." >&2; exit 2; fi' EXIT

INPUT="$(cat)" || exit 2
CMD="$(jq -er '.tool_input.command // ""' <<<"${INPUT}" 2>/dev/null)" || exit 2
MODE="$(jq -r '.permission_mode // ""' <<<"${INPUT}")" || exit 2

PROTECTED='(kube-system|kube-public|kube-node-lease|istio-system|cert-manager|prod|production|monitoring|argocd|flux-system|falco|kyverno|gatekeeper-system)'

# Most Bash calls name none of these tools. Leave before reading them in full.
BARE="${CMD//\\$'\n'/}"
BARE="${BARE//[\"\'\\]/}"
TOOLS='(^|[^[:alnum:]_-])(kubectl|k|helm|kind|terraform|tf|tofu)([^[:alnum:]_-]|$)'
[[ "${BARE}" =~ ${TOOLS} ]] || exit 0

decide() {
    jq -n --arg d "$1" --arg r "$2" '{
      hookSpecificOutput: {
        hookEventName: "PreToolUse",
        permissionDecision: $d,
        permissionDecisionReason: $r
      }
    }' || exit 2
    exit 0
}

deny() { decide deny "$1"; }

# An ask waits until the whole command is read: a later part may be a deny.
ASK_REASON=""
ask() { ASK_REASON="${ASK_REASON:-$1}"; }

# ─── the policy ────────────────────────────────────────────────────────

# Set VERB to the first word that is not a flag or a flag's value.
# $1 lists the verbs the caller acts on. A flag without `=` may or may not take
# the next word; one of those verbs is never skipped as if it were a value.
find_verb() {
    local acted_on=" $1 "
    shift
    VERB=""
    while (($# > 0)); do
        case "$1" in
            -*=*) shift ;;
            --?* | -?)
                if (($# > 1)) && [[ "$2" != -* && "${acted_on}" != *" $2 "* ]]; then shift; fi
                shift
                ;;
            -*) shift ;;
            *)
                VERB="$1"
                return
                ;;
        esac
    done
}

# True when the shell fills VERB in at run time, so the hook cannot read it.
verb_is_hidden() { [[ "${VERB}" == *['$`{']* ]]; }

# Read kubectl or helm flags anywhere in the command into NAMESPACES, NAMES
# (what is left once flags and their values are gone), EVERYWHERE and EVERYTHING.
read_flags() {
    local arg letters
    NAMESPACES=()
    NAMES=()
    EVERYWHERE=0
    EVERYTHING=0
    while (($# > 0)); do
        arg="$1"
        shift
        case "${arg}" in
            --namespace=*) NAMESPACES+=("${arg#*=}") ;;
            --namespace)
                NAMESPACES+=("$1")
                shift
                ;;
            --all-namespaces | --all-namespaces=*) EVERYWHERE=1 ;;
            --all | --all=*) EVERYTHING=1 ;;
            --*=* | -- | -) ;;
            # Flags that never take the next word as their value.
            --cascade | --dry-run | --force | --help | --ignore-not-found | --interactive | --now | \
                --recursive | --wait | --disable-compression | --insecure-skip-tls-verify | \
                --match-server-version | --warnings-as-errors) ;;
            --*) shift ;;
            -*)
                # One or more short flags: -A, -n shop, -nshop, -n=shop, -Rn shop.
                letters="${arg#-}"
                while [[ -n "${letters}" ]]; do
                    case "${letters}" in
                        A*) EVERYWHERE=1 ;;
                        [Rih]*) ;;
                        n)
                            NAMESPACES+=("$1")
                            shift
                            ;;
                        n*)
                            letters="${letters#n}"
                            NAMESPACES+=("${letters#=}")
                            break
                            ;;
                        ?) shift ;;
                        *) break ;;
                    esac
                    letters="${letters#?}"
                done
                ;;
            *) NAMES+=("${arg}") ;;
        esac
    done
}

deny_protected_namespace_flag() {
    local ns
    for ns in "${NAMESPACES[@]}"; do
        [[ "${ns}" =~ ${PROTECTED} ]] && deny "Refusing $1 in protected namespace '${ns}'."
    done
}

is_namespace_type() {
    local type
    type="$(tr '[:upper:]' '[:lower:]' <<<"$1")"
    [[ "${type}" =~ (^|,)(ns|namespaces?)(\.[^,]*)?(,|$) ]]
}

check_kubectl() {
    local name type="" seen_verb=0
    find_verb "delete drain cordon uncordon taint" "$@"
    if verb_is_hidden; then
        ask "This hook cannot read which kubectl command would run. Approve it only if you can."
    fi
    case "${VERB}" in
        drain | cordon | uncordon | taint)
            ask "Node-level operation requires human approval."
            ;;
        delete)
            read_flags "$@"
            deny_protected_namespace_flag "kubectl delete"
            # TYPE NAME..., TYPE/NAME..., or a mix of the two after the verb.
            for name in "${NAMES[@]}"; do
                if [[ "${name}" == delete && ${seen_verb} -eq 0 ]]; then
                    seen_verb=1
                elif [[ "${name}" == */* ]]; then
                    is_namespace_type "${name%%/*}" && [[ "${name#*/}" =~ ${PROTECTED} ]] &&
                        deny "Refusing to delete protected namespace '${name#*/}'."
                elif [[ -z "${type}" ]]; then
                    type="${name}"
                elif is_namespace_type "${type}" && [[ "${name}" =~ ${PROTECTED} ]]; then
                    deny "Refusing to delete protected namespace '${name}'."
                fi
            done
            ((EVERYWHERE)) && deny "Refusing cluster-wide kubectl delete."
            ((EVERYTHING)) && deny "Refusing kubectl delete --all. Name the objects to delete."
            ask "kubectl delete requires human approval."
            ;;
    esac
}

check_helm() {
    find_verb "uninstall delete del un" "$@"
    if verb_is_hidden; then
        ask "This hook cannot read which helm command would run. Approve it only if you can."
    fi
    case "${VERB}" in
        uninstall | delete | del | un)
            read_flags "$@"
            deny_protected_namespace_flag "helm uninstall"
            ask "helm uninstall requires human approval."
            ;;
    esac
}

check_kind() {
    find_verb "delete" "$@"
    if verb_is_hidden; then
        ask "This hook cannot read which kind command would run. Approve it only if you can."
    fi
    [[ "${VERB}" == delete ]] && deny "Refusing to delete a kind cluster."
}

check_terraform() {
    local arg
    find_verb "apply destroy" "$@"
    if verb_is_hidden; then
        ask "This hook cannot read which Terraform command would run. Approve it only if you can."
    fi
    case "${VERB}" in
        destroy) deny "Refusing to destroy Terraform-managed infrastructure." ;;
        apply)
            for arg in "$@"; do
                case "${arg}" in
                    -destroy* | --destroy*) deny "Refusing terraform apply -destroy." ;;
                esac
            done
            ask "terraform apply requires human approval. Review the output of terraform plan first."
            ;;
    esac
}

# Check one simple command, given as its words.
check_command() {
    local words tool i
    words=("$@")
    for ((i = 0; i < ${#words[@]}; i++)); do
        tool="${words[i]##*/}"
        case "${tool%.exe}" in
            # The rest of the arguments arrive on stdin, where the hook cannot
            # see them. A trailing `$` stands for them.
            xargs | parallel) words+=('$') ;;
            kubectl | k) check_kubectl "${words[@]:i+1}" ;;
            helm) check_helm "${words[@]:i+1}" ;;
            kind) check_kind "${words[@]:i+1}" ;;
            terraform | tf | tofu) check_terraform "${words[@]:i+1}" ;;
        esac
    done
}

# ─── the shell reader ──────────────────────────────────────────────────
# TEXT is what is being read and POS the offset of the next character. The
# functions below share the `local` variables of the scan that called them.

scan_text() {
    local TEXT="$1" POS=0
    scan ""
}

end_word() {
    ((in_word)) || return
    case "${next_word}" in
        redirect) ;; # a file name, not an argument
        stdin) texts+=("${word}") ;;
        *)
            words+=("${word}")
            [[ "${word}" == *[[:space:]]* ]] && texts+=("${word}")
            case "${word##*/}" in
                bash | sh | zsh | dash | ksh | fish | eval | ssh | su | watch) runs_text=1 ;;
            esac
            ;;
    esac
    word=""
    in_word=0
    next_word=""
}

end_command() {
    end_word
    ((${#words[@]})) && check_command "${words[@]}"
    words=()
}

# A shell in the pipeline may run any quoted text, here-string or heredoc in it.
end_pipeline() {
    local text
    end_command
    if ((runs_text)); then
        for text in "${texts[@]}"; do scan_text "${text}"; done
    fi
    texts=()
    runs_text=0
}

# Read to the closing backtick and check what is inside.
read_backticks() {
    local inner="" c
    while ((POS < ${#TEXT})); do
        c="${TEXT:POS:1}"
        POS=$((POS + 1))
        case "${c}" in
            '`') break ;;
            \\)
                inner+="${TEXT:POS:1}"
                POS=$((POS + 1))
                ;;
            *) inner+="${c}" ;;
        esac
    done
    word+='$'
    scan_text "${inner}"
}

# Read text where only $(...), backticks and backslash are special, up to a
# closing double quote ($1 is '"') or to the end of a heredoc body ($1 is empty).
read_double_quoted() {
    local c len=${#TEXT}
    while ((POS < len)); do
        c="${TEXT:POS:1}"
        POS=$((POS + 1))
        case "${c}" in
            '"')
                [[ -n "$1" ]] && return
                word+="${c}"
                ;;
            \\)
                [[ "${TEXT:POS:1}" == $'\n' ]] || word+="${TEXT:POS:1}"
                POS=$((POS + 1))
                ;;
            '`') read_backticks ;;
            '$')
                word+='$'
                if [[ "${TEXT:POS:1}" == '(' ]]; then
                    POS=$((POS + 1))
                    scan ')'
                fi
                ;;
            *) word+="${c}" ;;
        esac
    done
}

expand_heredoc_body() {
    local TEXT="$1" POS=0 word=""
    read_double_quoted ""
}

# POS is just past `<<`. Remember the delimiter; the body starts at the next newline.
read_heredoc_delimiter() {
    local c delimiter="" quoted=0 strip=0
    if [[ "${TEXT:POS:1}" == - ]]; then
        strip=1
        POS=$((POS + 1))
    fi
    while [[ "${TEXT:POS:1}" == [$' \t'] ]]; do POS=$((POS + 1)); done
    while ((POS < ${#TEXT})); do
        c="${TEXT:POS:1}"
        case "${c}" in
            [[:space:]\;\|\&\<\>\(\)]) break ;;
            \' | \" | \\) quoted=1 ;;
            *) delimiter+="${c}" ;;
        esac
        POS=$((POS + 1))
    done
    heredocs+=("${strip}${quoted}${delimiter}")
}

# POS is at the start of a line. Step over the body of each heredoc opened on the
# line before. With no closing delimiter, leave the text to be read as commands.
read_heredoc_bodies() {
    local spec delimiter line body consumed found
    for spec in "${heredocs[@]}"; do
        delimiter="${spec:2}"
        body=""
        consumed=0
        found=0
        while IFS= read -r line; do
            consumed=$((consumed + ${#line} + 1))
            if [[ "${spec:0:1}" == 1 ]]; then
                while [[ "${line}" == $'\t'* ]]; do line="${line#?}"; done
            fi
            if [[ "${line}" == "${delimiter}" ]]; then
                found=1
                break
            fi
            body+="${line}"$'\n'
        done <<<"${TEXT:POS}"
        ((found)) || continue
        POS=$((POS + consumed))
        texts+=("${body}")
        if [[ "${spec:1:1}" == 0 && "${body}" == *['$`']* ]]; then expand_heredoc_body "${body}"; fi
    done
    heredocs=()
}

# Read commands from POS, up to an unquoted `)` when $1 is ')'.
scan() {
    local closer="$1" c n rest
    local word="" in_word=0 next_word="" runs_text=0
    local words texts heredocs
    words=()
    texts=()
    heredocs=()
    while ((POS < ${#TEXT})); do
        c="${TEXT:POS:1}"
        n="${TEXT:POS+1:1}"
        POS=$((POS + 1))
        case "${c}" in
            \\)
                POS=$((POS + 1))
                if [[ "${n}" != $'\n' ]]; then
                    word+="${n}"
                    in_word=1
                fi
                ;;
            \')
                rest="${TEXT:POS}"
                rest="${rest%%\'*}"
                word+="${rest}"
                in_word=1
                POS=$((POS + ${#rest} + 1))
                ;;
            '"')
                in_word=1
                read_double_quoted '"'
                ;;
            '`')
                in_word=1
                read_backticks
                ;;
            '$')
                in_word=1
                case "${n}" in
                    '(')
                        word+='$'
                        POS=$((POS + 1))
                        scan ')'
                        ;;
                    '"') ;;
                    \')
                        # $'...' is the one single-quoted form with backslash escapes.
                        POS=$((POS + 1))
                        while ((POS < ${#TEXT})) && [[ "${TEXT:POS:1}" != \' ]]; do
                            [[ "${TEXT:POS:1}" == \\ ]] && POS=$((POS + 1))
                            word+="${TEXT:POS:1}"
                            POS=$((POS + 1))
                        done
                        POS=$((POS + 1))
                        ;;
                    *) word+='$' ;;
                esac
                ;;
            ' ' | $'\t') end_word ;;
            $'\n')
                end_word
                ((${#heredocs[@]})) && read_heredoc_bodies
                # A line that ends in `|` continues its pipeline on the next one.
                ((${#words[@]})) && end_pipeline
                ;;
            ';') end_pipeline ;;
            '&') if [[ "${n}" == '>' ]]; then end_word; else end_pipeline; fi ;;
            '|')
                if [[ "${n}" == '|' ]]; then
                    POS=$((POS + 1))
                    end_pipeline
                else
                    [[ "${n}" == '&' ]] && POS=$((POS + 1))
                    end_command
                fi
                ;;
            '(')
                end_word
                scan ')'
                ;;
            ')')
                end_pipeline
                [[ "${closer}" == ')' ]] && return
                ;;
            '<' | '>')
                # The digits in `2>file` name a descriptor and are not an argument.
                if [[ "${word}" != *[!0-9]* ]]; then
                    word=""
                    in_word=0
                fi
                end_word
                if [[ "${n}" == '(' ]]; then
                    POS=$((POS + 1))
                    word='$'
                    in_word=1
                    scan ')'
                elif [[ "${c}${TEXT:POS:2}" == '<<<' ]]; then
                    POS=$((POS + 2))
                    next_word=stdin
                elif [[ "${c}${n}" == '<<' ]]; then
                    POS=$((POS + 1))
                    read_heredoc_delimiter
                else
                    while [[ "${TEXT:POS:1}" == ['<>&|'] ]]; do POS=$((POS + 1)); done
                    next_word=redirect
                fi
                ;;
            '#')
                if ((in_word)); then
                    word+='#'
                else
                    rest="${TEXT:POS}"
                    rest="${rest%%$'\n'*}"
                    POS=$((POS + ${#rest}))
                fi
                ;;
            *)
                word+="${c}"
                in_word=1
                ;;
        esac
    done
    end_pipeline
}

scan_text "${CMD}"

if [[ -n "${ASK_REASON}" ]]; then
    # bypassPermissions skips prompts, and only a deny is documented to hold there.
    if [[ "${MODE}" == bypassPermissions ]]; then
        deny "${ASK_REASON} This session skips approval prompts, so a person has to run it."
    fi
    decide ask "${ASK_REASON}"
fi
exit 0
