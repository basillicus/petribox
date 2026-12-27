# description: opencode, terminal coding agent
as_user "curl -fsSL https://opencode.ai/install | bash -s -- ${VERSION:+--version $VERSION}"
add_to_rc 'export PATH="$HOME/.opencode/bin:$PATH"'
