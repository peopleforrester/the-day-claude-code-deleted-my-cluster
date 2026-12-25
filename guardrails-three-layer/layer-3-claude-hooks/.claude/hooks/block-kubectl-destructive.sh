#!/usr/bin/env bash
# ABOUTME: Layer 3 PreToolUse hook - guard kubectl, helm, kind, terraform and tofu commands that delete or replace infrastructure.
# ABOUTME: Denies cluster-wide and protected deletes; sends other deletes, terraform apply and node operations (drain/cordon/taint) to 'ask'.
#
# Runs on bash 3.2 (macOS) and later. lib/read-command.sh reads the command as a
# shell would, so quotes, chains, wrappers and a flag before the verb do not hide
# a delete, and text another program is only handed (a commit message, a file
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

MODE="$(jq -r '.permission_mode // empty' <<<"${INPUT}")"
PROTECTED='(kube-system|kube-public|kube-node-lease|istio-system|cert-manager|prod|production|monitoring|argocd|flux-system|falco|kyverno|gatekeeper-system)'

NAMESPACE_TYPE='^([Nn][Ss]|[Nn][Aa][Mm][Ee][Ss][Pp][Aa][Cc][Ee][Ss]?)([.].*)?$'
PROGRAMS='kubectl|kind|helm|terraform|tofu|(^|[^A-Za-z0-9_])(k|tf)([^A-Za-z0-9_]|$)'
ASK_REASON=""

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
                    deny "Refusing kubectl delete all --all."  # guardrails:allow-destructive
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

check_program() {
    # shellcheck disable=SC2154 # read-command.sh sets words
    case "$1" in
        kubectl|k) check_kubectl "${words[@]:at}" ;;
        helm) check_helm "${words[@]:at}" ;;
        kind) check_kind "${words[@]:at}" ;;
        terraform|tf) check_terraform terraform "${words[@]:at}" ;;
        tofu) check_terraform tofu "${words[@]:at}" ;;
    esac
}

read_command "${PROGRAMS}"

if [[ -n "${ASK_REASON}" ]]; then
    # The hook docs promise a deny holds when prompts are bypassed, not an ask.
    [[ "${MODE}" == bypassPermissions ]] && deny "${ASK_REASON} This session bypasses permission prompts, so nobody would be asked."
    decide ask "${ASK_REASON}"
fi
JUDGED=1
exit 0
