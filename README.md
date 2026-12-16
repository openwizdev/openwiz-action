# setup-openwiz

Install [OpenWiz v0.1.3](https://github.com/openwizdev/OpenWiz/releases/tag/v0.1.3)
on GitHub-hosted Ubuntu x64, Ubuntu arm64 or macOS arm64 runners. Later steps
in the job can call `openwiz` directly.

## Preview a fleet tick

Replace `<commit-sha>` with the full 40-character commit of this action you
reviewed. Run this in a repository configured for OpenWiz, with the GitHub CLI
available on the runner.

```yaml
permissions:
  contents: read
  issues: read
  pull-requests: read
jobs:
  preview:
    runs-on: ubuntu-24.04
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1
        with:
          persist-credentials: false
      - uses: openwizdev/openwiz-action@<commit-sha>
        with:
          run: 'openwiz fleet tick --dry-run --json'
```

Omit `run` to install only. The input accepts one command starting with
`openwiz`. Quotes group arguments. Shell substitutions, pipes and redirects
are never evaluated. The command inherits the job's GitHub token as
`GITHUB_TOKEN` and returns its own output and exit status. Use trusted
arguments and grant only the permissions the command needs.

## Verification and reuse

The installer downloads the public release's
[SHA256SUMS](https://github.com/openwizdev/OpenWiz/releases/download/v0.1.3/SHA256SUMS)
over HTTPS and checks its pinned SHA-256 digest before selecting the runner's
archive. It verifies the archive before extracting the CLI and runtime.
Each of the two downloads has a 60-second limit including connection time.

Repeated installs in the same job verify both files again from the runner's
temporary directory without downloading anything. A missing or altered file
in an existing cache fails the step. Start a fresh job to rebuild the cache.
The installer sends no telemetry and uploads nothing. Commands you choose
to run can make their own requests.

Licensed under the [Apache License 2.0](LICENSE).
