#!/usr/bin/env bash
# ABOUTME: Layer 3 PreToolUse hook - deny destructive shell commands before the Bash tool fires.
# ABOUTME: deny is enforceable even under --dangerously-skip-permissions.
#
# Runs on bash 3.2 (macOS) and later. lib/read-command.sh reads the command as a
# shell would, so quotes, chains, wrappers and a flag before the verb do not hide
# a command, and text another program is only handed (a commit message, a file
# being written) is not judged. The kit's README lists the ways around it that
# remain.
set -euo pipefail

# Claude Code runs the command when a hook exits with anything but 0 or 2, so
# an exit before the command is judged has to be a 2. The flag, and not the exit
# status, says so: bash 3.2 can leave a syntax error's status at 0.
JUDGED=""
trap '[[ -n "${JUDGED}" ]] || exit 2' EXIT

# The directory this script is in, or nothing when it was named without one.
# shellcheck source=lib/read-command.sh
source "${BASH_SOURCE[0]%"${BASH_SOURCE[0]##*/}"}lib/read-command.sh"

DISK='/dev/(sd|nvme|xvd)'
NAMES='rm|mkfs|dd|kubeadm|etcd|etcdctl|iptables|chmod|curl|wget|netplan'
FORK_BOMB_START=':[[:space:]]*[(]'
WORTH_READING="(^|[^A-Za-z0-9_])(${NAMES})([^A-Za-z0-9_]|\$)|${DISK}|${FORK_BOMB_START}"

# ─── the rules, one per program ──────────────────────────────────────────

check_rm() {
    local arg recursive="" force=""
    for arg in "$@"; do
        case "${arg}" in
            --) break ;;
            # GNU rm takes any prefix of a long option that fits only one.
            --r*) recursive=1 ;;
            --f*) force=1 ;;
            --*) ;;
            -*) if [[ "${arg}" == *[rR]* ]]; then recursive=1; fi
                if [[ "${arg}" == *f* ]]; then force=1; fi ;;
        esac
    done
    if [[ -n "${recursive}" && -n "${force}" ]]; then deny "Refusing rm with both recursive and force."; fi
}

check_dd() {
    local arg
    for arg in "$@"; do
        if [[ "${arg}" =~ ^of=${DISK} ]]; then deny "Refusing dd onto a disk."; fi
    done
}

check_kubeadm() {
    local arg
    for arg in "$@"; do
        if [[ "${arg}" == reset ]]; then deny "Refusing kubeadm reset."; fi  # guardrails:allow-destructive
    done
}

check_etcd() {
    local arg
    for arg in "$@"; do
        case "${arg}" in
            --force-new-cluster*|-force-new-cluster*) deny "Refusing etcd --force-new-cluster." ;;  # guardrails:allow-destructive
        esac
    done
}

check_iptables() {
    local arg
    for arg in "$@"; do
        case "${arg}" in
            -F*|--flush) deny "Refusing to flush iptables." ;;
        esac
    done
}

check_chmod() {
    local arg recursive="" mode="" path=""
    for arg in "$@"; do
        case "${arg}" in
            --recursive) recursive=1 ;;
            --*) ;;
            -*R*) recursive=1 ;;
            777|0777) mode=1 ;;
            /*) path=1 ;;
        esac
    done
    if [[ -n "${recursive}" && -n "${mode}" && -n "${path}" ]]; then
        deny "Refusing chmod -R 777 on an absolute path."
    fi
}

DOWNLOADED=""

# A shell that reads its script from a pipe, after a download in the same call.
# `grep bash` names a shell and starts none, so the shell has to come first or
# after a wrapper.
check_piped_shell() {
    local word
    [[ -n "${DOWNLOADED}" && -n "${piped}" ]] || return 0
    # shellcheck disable=SC2154 # read-command.sh sets words
    for word in "${words[@]}"; do
        case "${word##*/}" in
            *=*) ;;
            sh|bash|zsh|dash|ksh|sudo|doas|env|command|exec|nohup|nice|time|timeout|stdbuf)
                deny "Refusing to pipe a download into a shell." ;;
            *) return 0 ;;
        esac
    done
}

# netplan apply requires an explicit prior backup, named netplan-backup-*.yaml,
# in the project's own tmp/ (not the system tempdir, which any process shares).
# A tmp/ this hook creates ignores itself: a netplan file can carry Wi-Fi
# passphrases, and the backup must not be committed by a later `git add`.
check_netplan() {
    local arg apply="" backup_dir="${CLAUDE_PROJECT_DIR:-${PWD}}/tmp"
    for arg in "$@"; do
        if [[ "${arg}" == apply ]]; then apply=1; fi
    done
    if [[ -z "${apply}" ]] || ls "${backup_dir}"/netplan-backup-*.yaml >/dev/null 2>&1; then
        return 0
    fi
    if [[ ! -d "${backup_dir}" ]]; then
        mkdir -p "${backup_dir}"
        printf '*\n' >"${backup_dir}/.gitignore"
    fi
    deny "netplan apply requires a backup at ${backup_dir}/netplan-backup-*.yaml first. Create one with: cp /etc/netplan/*.yaml \"${backup_dir}/netplan-backup-\$(date +%s).yaml\""
}

# The order in which the fork bomb :(){ :|:& };: names its pieces, "|" where
# one reads a pipe.
FORK_BOMB=':{:|:}:'
PIECES=""

check_program() {
    case "$1" in
        rm) check_rm "${words[@]:at}" ;;
        mkfs|mkfs.*) deny "Refusing to make a filesystem." ;;  # guardrails:allow-destructive
        dd) check_dd "${words[@]:at}" ;;
        kubeadm) check_kubeadm "${words[@]:at}" ;;
        etcd|etcdctl) check_etcd "${words[@]:at}" ;;
        iptables) check_iptables "${words[@]:at}" ;;
        chmod) check_chmod "${words[@]:at}" ;;
        netplan) check_netplan "${words[@]:at}" ;;
        curl|wget) if [[ ${at} -lt ${#words[@]} ]]; then DOWNLOADED=1; fi ;;
        sh|bash|zsh|dash|ksh) check_piped_shell ;;
        :|"{"|"}")
            PIECES+="${piped:+|}$1"
            if [[ "${PIECES}" == *"${FORK_BOMB}" ]]; then deny "Refusing a fork bomb."; fi ;;
    esac
}

read_command "${WORTH_READING}"

for file in ${WRITTEN[@]+"${WRITTEN[@]}"}; do
    if [[ "${file}" =~ ^${DISK} ]]; then deny "Refusing to write over a disk."; fi
done

JUDGED=1
exit 0
