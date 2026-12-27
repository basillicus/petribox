# description: GitHub CLI, and git over https with the same token (petribox secret NAME GH_TOKEN)
# needs: mise
as_user "mise use -g gh@${VERSION:-latest}"
# System-wide, so that dotfiles with their own ~/.gitconfig do not undo it.
git config --system credential.https://github.com.helper '!gh auth git-credential'
