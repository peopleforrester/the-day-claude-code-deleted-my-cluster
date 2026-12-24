#!/usr/bin/env bash
# ABOUTME: Shared by the two Layer 3 Bash guards - reads the hook's input and splits its command into words as a shell does.
# ABOUTME: Sourced, never run. The guard that sources it defines check_program and calls read_command.
#
# shellcheck disable=SC2016 # '$()' stands in for output known only at run time
#
# shellcheck disable=SC2034 # JUDGED is read by the trap in the guard, WRITTEN by block-destructive-bash.sh
#
# Runs on bash 3.2 (macOS) and later.

if ! command -v jq >/dev/null; then
    echo "Blocked: this guard needs jq to read the command. Install jq." >&2
    exit 2
fi

INPUT="$(cat)"
if ! CMD="$(jq -er '.tool_input | .command // ""' <<<"${INPUT}" 2>/dev/null)"; then
    echo "Blocked: this guard could not read the hook input." >&2
    exit 2
fi
export LC_ALL=C

NL=$'\n'
SQ="'"
# Regexes, not globs: a glob on a long word is slow in bash 3.2. The PLAIN pair
# are runs of characters with no meaning to the shell, unquoted and in "...".
PLAIN='^[A-Za-z0-9_./:=,@%+-]+'
PLAIN_IN_DOUBLE='^[^"\`$]+'
MAY_BE_COMMAND='[[:space:]>]'
# A name can be split over two lines by a backslash or spelled in $'...', so a
# command with either is always read.
NAME_MAY_HIDE="\\\\${NL}|[\$]'"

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

# ─── reading the command as a shell does ─────────────────────────────────

SHELL_SEEN=""

# Hands each word of one simple command to the guard's check_program, as a
# program's name without its path. Every word, so a wrapper (sudo, env, xargs,
# timeout, kubectl exec --) needs no list here. check_program can also read:
#   words   the whole command
#   at      how many of them come up to and including this one, so
#           "${words[@]:at}" is what follows the program
#   piped   set when the command's input is a pipe
check_command() {
    local word program at=0
    for word in "$@"; do
        at=$((at + 1))
        program="${word}"
        if [[ "${program}" =~ / ]]; then program="${program##*/}"; fi
        program="${program%.exe}"
        case "${program}" in
            sh|bash|zsh|dash|ksh|eval|source|trap|ssh|su|watch|parallel) SHELL_SEEN=1 ;;
        esac
        check_program "${program}"
    done
}

# The text being read, by line, and the position in it: LINES_IN[ROW]. LINE is a
# window on that line, read from COL, and TAIL what follows the window, because
# bash takes time by the length of the string each time it reads one character.
LINES_IN=() ROW=0 COL=0 LINE="" TAIL=""
WINDOW=512
HEREDOCS=()     # delimiters whose bodies start at the next line, "q" or "e" first
TEXTS=()        # strings a shell in this command may run: quoted arguments, heredocs
EXPANDED=()     # heredoc bodies the shell expands, so their $(...) runs
WRITTEN=()      # files a redirection writes to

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
            [[ "${target}" == write ]] && WRITTEN+=("${word}")
            [[ "${word}" =~ ${MAY_BE_COMMAND} ]] && TEXTS+=("${word}")
        fi
        target=""
    fi
    word="" quoted=""
}

end_command() {
    end_word
    target=""
    if [[ ${#words[@]} -gt 0 ]]; then
        check_command "${words[@]}"
        piped=""
    fi
    words=()
}

# Reads commands up to $1: ")", a backtick, or nothing for the whole text.
read_commands() {
    local close="$1" c next
    local word="" quoted="" target=""   # target: the word is a redirection's file (read or write) or heredoc delimiter
    local piped="${piped:-}"            # a subshell reads its caller's pipe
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
            ";"|")") end_command ;;
            "|") end_command
                case "${next}" in
                    "|") COL=$((COL + 1)) ;;
                    "&") COL=$((COL + 1)); piped=1 ;;
                    *) piped=1 ;;
                esac ;;
            "&") if [[ "${next}" == ">" ]]; then end_word; else end_command; fi ;;
            "<"|">")
                if [[ "${word}" =~ ^[0-9]+$ ]]; then word=""; fi
                end_word
                case "${LINE:COL-1:3}" in
                    "<("*|">("*) COL=$((COL + 1)); read_commands ")"; word+='$()' ;;
                    "<<<") COL=$((COL + 2)); target="read" ;;
                    "<<-") COL=$((COL + 2)); target="heredoc" ;;
                    "<<"*) COL=$((COL + 1)); target="heredoc" ;;
                    *) target="read"
                        while [[ "${LINE:COL-1:1}" == [\<\>\&\|] ]]; do
                            if [[ "${LINE:COL-1:1}" == ">" ]]; then target="write"; fi
                            COL=$((COL + 1))
                        done
                        COL=$((COL - 1)) ;;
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

# Reads all of CMD, unless it names nothing that $1, a regex, matches however
# it is quoted. Most commands do not.
read_command() {
    local expanded=0 text=0 word
    if ! [[ "${CMD}" =~ ${NAME_MAY_HIDE} ]] && ! [[ "$(tr -d "\"'\\\\" <<<"${CMD}")" =~ $1 ]]; then
        return 0
    fi
    load "${CMD}"
    read_commands ""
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
}
