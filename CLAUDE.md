# Working on Kitab Clipper

- **Everything about Kitab Clipper must be published using the `kitabclipper` git identity and GitHub account**:
  commits, pushes, tags, releases, pull requests, issues and comments. Never use another account.
- Before publishing, check that `git var GIT_AUTHOR_IDENT`, `git remote get-url origin` and `gh api user --jq .login`
  all show `kitabclipper`. If one doesn't, stop and say so; don't publish or change any sign-in.
