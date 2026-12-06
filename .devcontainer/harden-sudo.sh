#!/usr/bin/env bash
#
# Put `sudo` behind a password that only you know.
#
#   harden-sudo.sh          set a password and require it for every sudo call
#   harden-sudo.sh --undo   put the stock passwordless rule back
#
# By default the `vscode` user has passwordless sudo (NOPASSWD:ALL) and a
# locked login password, so any process running as `vscode` -- an autonomous
# agent included -- becomes root by asking. This script, run once by a human
# in a real terminal, sets a login password you type (never stored in any
# image layer) and replaces the rule with one that asks for that password on
# every call: sudo keeps no timestamp for `vscode`, so a process cannot ride
# on the password you typed a minute ago.
#
# It only works on the stock set-up: the rule file holding exactly
# `vscode ALL=(root) NOPASSWD:ALL`, no login password, and no other sudoers
# rule for `vscode`. Anything else it refuses before asking for a password.
# Every change and its check run in one root shell started while sudo is still
# passwordless, so if sudo does not then ask for the password, or does not
# accept it, that same shell puts the stock rule and the locked password back.
#
# What it does not do -- read this before relying on it:
#
# * It is no boundary while `vscode` can reach a Docker daemon. With the
#   host's Docker socket in the container (the docker-outside-of-docker
#   feature), a process can start a container that mounts any path as root,
#   no sudo involved. There this script is a speed bump, nothing more.
# * Start-up steps that use sudo fail after the container restarts, because
#   nobody is there to type the password. The docker-outside-of-docker
#   feature's entrypoint is one: Docker stops working after a restart until
#   you start its socket proxy by hand (the closing message says how).
# * A process running as `vscode` can shadow `sudo` with a wrapper -- a shell
#   alias or function, or a file earlier on PATH -- and collect the password
#   the next time you type it.
# * Until you run it, sudo is passwordless (container set-up needs that), so
#   whatever ran as `vscode` before you did could have locked it first or
#   left something behind. Run it early, right after setup.
# * It lives in the workspace, which an agent can write to. Look at
#   `git status` and `git diff .devcontainer/` before you run it.

set +x
set -euo pipefail

readonly USER_NAME="vscode"
readonly SUDOERS_FILE="/etc/sudoers.d/${USER_NAME}"
# sudo skips files in sudoers.d whose name contains a dot, so a staged copy
# left behind by a failure is never read as a rule.
readonly STAGED_SUDOERS_FILE="${SUDOERS_FILE}.harden-sudo"
# usermod and chpasswd keep the previous shadow database here, hash and all.
readonly SHADOW_BACKUP="/etc/shadow-"
readonly MIN_LEN=8
readonly DOCKER_INIT="/usr/local/share/docker-init.sh"
readonly DOCKER_INIT_PID="/tmp/vscr-docker-from-docker.pid"

# The pieces below run as root through `sh -c`, with the arguments user, live
# rule, staging path and shadow backup. The password reaches them on stdin
# only, so it never shows up in argv.
IFS= read -r -d '' ROOT_PREAMBLE <<'EOF' || true
set -eu
trap "" INT TERM HUP
user=$1 live=$2 staged=$3 shadow_backup=$4
stock_rule="$user ALL=(root) NOPASSWD:ALL"
gated_rule="Defaults:$user timestamp_timeout=0
$user ALL=(root) ALL"

grants() {
  LC_ALL=C sudo -l -U "$user" | {
    listing=false
    while IFS= read -r line; do
      case $line in
        *"may run the following commands"*) listing=true; continue ;;
      esac
      line=${line#"${line%%[![:space:]]*}"}
      if [ "$listing" = true ] && [ -n "$line" ]; then
        printf "%s\n" "$line"
      fi
    done
  }
}

is_lock_marker() {
  case $1 in
    "" | *[!!*]*) return 1 ;;
  esac
}

put_rule() {
  rm -f "$staged"
  (umask 0337 && printf "%s\n" "$1" > "$staged")
  visudo -cf "$staged" >/dev/null
  mv -f "$staged" "$live"
}

forget_password() {
  is_lock_marker "$1"
  usermod -p "$1" "$user"
  sed -i -e "s/^$user:[^:]*:/$user:$1:/" "$shadow_backup"
}

# Exit 10: the rule is not the stock one. Exit 11: the account has a login
# password, or none that is locked. Exit 12: other rules grant it sudo.
check_stock() {
  rule=""
  while IFS= read -r line || [ -n "$line" ]; do
    rule="$rule$line
"
  done < "$live"
  [ "$rule" = "$stock_rule
" ] || exit 10
  entry=$(getent shadow "$user") || exit 11
  locked=${entry#*:}
  locked=${locked%%:*}
  is_lock_marker "$locked" || exit 11
  [ "$(grants)" = "(root) NOPASSWD: ALL" ] || exit 12
}
EOF
readonly ROOT_PREAMBLE
IFS= read -r -d '' PREFLIGHT_STEPS <<'EOF' || true
check_stock
EOF
readonly ROOT_PREFLIGHT="${ROOT_PREAMBLE}${PREFLIGHT_STEPS}"
# Exit 3-6: the gate did not come up as intended and the start state is back.
# Exit 9: putting the start state back failed too.
IFS= read -r -d '' HARDEN_STEPS <<'EOF' || true
IFS= read -r pw
check_stock
fail() {
  if put_rule "$stock_rule" && forget_password "$locked"; then
    exit "$1"
  fi
  exit 9
}
printf "%s:%s\n" "$user" "$pw" | chpasswd || fail 3
put_rule "$gated_rule" || fail 3
visudo -c >/dev/null || fail 3
if refusal=$(LC_ALL=C runuser -u "$user" -- sudo -k -n true 2>&1); then
  fail 4
fi
case $refusal in
  *"a password is required"*) ;;
  *) fail 4 ;;
esac
printf "%s\n" "$pw" | runuser -u "$user" -- sudo -k -S -p "" true >/dev/null 2>&1 || fail 5
[ "$(grants)" = "(root) ALL" ] || fail 6
EOF
readonly ROOT_HARDEN="${ROOT_PREAMBLE}${HARDEN_STEPS}"
# Exit 7: the stock rule could not be put back. Exit 8: it is back, but the
# password could not be locked and scrubbed from the shadow backup.
IFS= read -r -d '' UNDO_STEPS <<'EOF' || true
put_rule "$stock_rule" || exit 7
forget_password "!" || exit 8
EOF
readonly ROOT_UNDO="${ROOT_PREAMBLE}${UNDO_STEPS}"

die() {
  echo "error: $*" >&2
  exit 1
}

# Succeeds when sudo asks for a password, fails when it runs without one, and
# stops the script on any other refusal. sudo gives a user without any rule
# the same answer as a gated one; telling those apart takes the password.
sudo_asks_for_password() {
  local refusal
  sudo -k
  if refusal="$(LC_ALL=C sudo -n true 2>&1)"; then
    return 1
  fi
  case "${refusal}" in
    *"a password is required"*) return 0 ;;
  esac
  die "sudo does not work for ${USER_NAME}: ${refusal:-it gave no reason}"
}

read_password() {
  local prompt=$1
  # read assigns the caller's variable by name: a nameref (local -n) needs
  # bash 4.3, and macOS ships 3.2.
  IFS= read -rs -p "${prompt}" "$2"
  echo
}

explain_docker_after_restart() {
  echo "  * After the container restarts, start-up steps that use sudo fail,"
  echo "    because nobody is there to type the password."
  if [ -f "${DOCKER_INIT}" ]; then
    echo "    This container has the docker-outside-of-docker entrypoint, so Docker"
    echo "    stops working after a restart until you run, typing the password:"
    echo "      sudo sh -c 'rm -f ${DOCKER_INIT_PID} && ${DOCKER_INIT}'"
  fi
}

harden() {
  if sudo_asks_for_password; then
    case "$(passwd -S "${USER_NAME}" 2>/dev/null || true)" in
      "${USER_NAME} P "*)
        echo "sudo already asks for a password, and '${USER_NAME}' has one. Nothing changed."
        echo "This script did not check that the password opens sudo; 'sudo -v' tells you."
        exit 0
        ;;
    esac
    die "sudo asks for a password but '${USER_NAME}' has none it could accept, so this script did not set that up; rebuild the container"
  fi

  local root_status=0
  sudo -n sh -c "${ROOT_PREFLIGHT}" sh "${root_args[@]}" || root_status=$?
  case "${root_status}" in
    0) ;;
    10) die "${SUDOERS_FILE} is not the stock '${USER_NAME} ALL=(root) NOPASSWD:ALL'; refusing to replace a rule this script did not expect" ;;
    11) die "'${USER_NAME}' already has a login password (or an empty one); refusing, because undoing this would destroy it" ;;
    12) die "other sudoers rules grant '${USER_NAME}' sudo too ('sudo -l' lists them); refusing, because they would stay passwordless" ;;
    *) die "cannot check the sudo set-up (root shell exited ${root_status})" ;;
  esac

  echo "This will set a login password for '${USER_NAME}' and require it for every sudo."
  echo "The password is read from the terminal and never stored in any image."
  explain_docker_after_restart
  echo

  # Prompt twice, confirm match, enforce a minimum length. Loop until valid.
  local pw pw2
  while true; do
    read_password "New sudo password: " pw
    read_password "Retype password:   " pw2
    if [ "${pw}" != "${pw2}" ]; then
      echo "passwords do not match; try again." >&2
      continue
    fi
    if [ "${#pw}" -lt "${MIN_LEN}" ]; then
      echo "password must be at least ${MIN_LEN} characters; try again." >&2
      continue
    fi
    break
  done
  unset pw2

  root_status=0
  printf '%s\n' "${pw}" | sudo -n sh -c "${ROOT_HARDEN}" sh "${root_args[@]}" \
    || root_status=$?
  unset pw
  local restored="the stock rule and the locked password are back in place"
  case "${root_status}" in
    0) ;;
    3) die "could not put the new rule in place; ${restored}" ;;
    4) die "sudo still ran without a password under the new rule; ${restored}" ;;
    5) die "sudo did not accept the password just set (does a sudoers default such as rootpw ask for another?); ${restored}" ;;
    6) die "other sudoers rules still grant '${USER_NAME}' sudo; ${restored}" ;;
    9) die "the new rule did not work and putting the start state back failed too; rebuild the container" ;;
    1[0-2]) die "the sudo set-up changed while you typed; nothing was changed" ;;
    *) die "the root shell exited ${root_status}; check 'sudo -l', or rebuild the container" ;;
  esac

  echo
  echo "Done. Every 'sudo' now asks for the password you just set."
  echo
  echo "What this does not give you:"
  echo "  * If '${USER_NAME}' can reach a Docker daemon (the host's socket, via the"
  echo "    docker-outside-of-docker feature), a process can still become root"
  echo "    through a container, without sudo. Then this is a speed bump only."
  explain_docker_after_restart
  echo "  * A process running as '${USER_NAME}' can put a wrapper in front of 'sudo'"
  echo "    and collect the password when you next type it."
  echo "  * Until a moment ago sudo was passwordless. If an agent ran earlier in"
  echo "    this container's life, treat that window as untrusted."
  echo
  echo "To undo: run '$0 --undo' and type the password."
  echo "Forgot the password? Rebuild the container."
}

undo() {
  if ! sudo_asks_for_password; then
    echo "sudo does not ask for a password; nothing to undo."
    exit 0
  fi

  local pw root_status=0
  read_password "Current sudo password: " pw
  printf '%s\n' "${pw}" | sudo -k -S -p '' sh -c "${ROOT_UNDO}" sh "${root_args[@]}" \
    2>/dev/null || root_status=$?
  unset pw
  case "${root_status}" in
    0) ;;
    7) die "could not put the stock rule back; nothing was changed" ;;
    8) die "the stock rule is back, but the password could not be locked; run \"sudo usermod -p '!' ${USER_NAME}\"" ;;
    *) die "sudo did not accept the password; nothing was changed" ;;
  esac
  echo "Done. sudo is passwordless again and '${USER_NAME}' has no login password."
}

case "${1:-}" in
  "") mode=harden ;;
  --undo) mode=undo ;;
  *) die "usage: $0 [--undo]" ;;
esac

# Human-only: refuse to run without a terminal on both ends. This stops a
# headless agent from driving the prompts.
if [ ! -t 0 ] || [ ! -t 1 ]; then
  die "this script must be run interactively in a terminal (a human types the password)"
fi

# Run as root it would set the password and then fail its own check, because
# root is never asked for one.
current_user="$(id -un)" || die "cannot tell which user is running this script"
if [ "${current_user}" != "${USER_NAME}" ]; then
  die "run this as '${USER_NAME}', without sudo; you are '${current_user}'"
fi

command -v sudo >/dev/null || die "'sudo' is not installed, so there is nothing to gate"
command -v flock >/dev/null || die "'flock' is required to serialize hardening attempts"

# Lock the home directory itself: it always exists and belongs to the user, so
# no run can leave a lock file behind that the next one is not allowed to open.
exec 9<"${HOME}"
flock -n 9 || die "another sudo hardening attempt is already running"

root_args=("${USER_NAME}" "${SUDOERS_FILE}" "${STAGED_SUDOERS_FILE}" "${SHADOW_BACKUP}")
"${mode}"
