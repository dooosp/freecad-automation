#!/usr/bin/env bash
# Install the action-provided tools in the lookup roots of the sealed study.
set -euo pipefail

account_home="$(python -c 'import os, pwd; print(pwd.getpwuid(os.getuid()).pw_dir)')"
node_bin="$(command -v node)"
node_prefix="$(dirname "$(dirname "${node_bin}")")"
case "${node_prefix}" in
  "${RUNNER_TOOL_CACHE}"/node/*/*) ;;
  *) echo "Unexpected setup-node installation ${node_prefix}" >&2; exit 1 ;;
esac
test "${node_bin}" = "${node_prefix}/bin/node"
test -x "${node_prefix}/bin/npm"
reviewed_root="${account_home}/.local"
install -d -m 0755 "${reviewed_root}"
cp -a "${node_prefix}/." "${reviewed_root}/"
uv_binary="$(python -c 'import os, sysconfig; print(os.path.join(sysconfig.get_path("scripts"), "uv"))')"
install -m 0755 "${uv_binary}" "${reviewed_root}/bin/uv"
export PATH="${reviewed_root}/bin:/usr/bin:/bin:/usr/sbin:/sbin"
uv --version
node --version
npm --version
printf '%s\n' "${reviewed_root}/bin" >> "${GITHUB_PATH}"
