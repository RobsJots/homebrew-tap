# GitHub-to-Homebrew Tap Automation

**Bring more GitHub-hosted macOS applications into Homebrew, and manage them alongside the applications already available through existing taps.**

This project generates and maintains Homebrew casks from compatible GitHub releases. It is intended for people who want one place to manage their applications and for developers who want a straightforward way to distribute their own software through Homebrew.

> **Project status:** The personal tap has completed a live onboarding, publication, installation, and launch test with VoxtMini. Automated upgrades, broader release compatibility, and independent template deployments still need testing.

## Why this exists

Not every open-source macOS application on GitHub has a Homebrew cask. When an application is missing, installing and updating it often means using a separate download or updater. Over time, that makes it harder to keep track of what is installed and which applications need attention.

The idea is simple: **if a compatible macOS application is released on GitHub, make it possible to manage that application through Homebrew even when an existing cask is unavailable.** The system examines its releases, generates a cask, publishes it to a personal tap, and maintains the definition as new releases become available. Homebrew and Homebrew management applications can then provide a more consistent installation and update experience.

This doesn't replace Homebrew's existing catalog. It fills gaps in it.

### For independent developers

Independent macOS developers can use this project to create and maintain their own Homebrew taps, making their applications available for installation and updates through Homebrew without submitting them to the official Homebrew repository.

By deploying the repository template under their own GitHub account, developers gain an automated distribution and maintenance system that integrates with their existing GitHub release process.

This gives independent developers greater control over how their software is distributed while providing users with a familiar, standardized installation and update experience.

### Remote-first by design

Release inspection, cask generation, publication, and maintenance run on GitHub Actions rather than on a personal computer. No always-on Mac, local packaging service, or background watcher is needed. That keeps local storage, processing, electricity use, and maintenance overhead down. Efficient use of GitHub runners also helps reduce contention and unnecessary waiting.

Homebrew still downloads and installs applications on the destination Mac. GitHub Actions has its own quotas and availability limits.

## How it works

```text
GitHub application release
        |
        v
Submit repository URL to your tap
        |
        v
GitHub Actions checks the release and macOS application
        |
        v
Generate and validate Homebrew cask
        |
        v
Publish cask and update registry/dashboard
        |
        v
Install and manage the app through Homebrew
```

A tap maintainer can submit a repository using GitHub Actions or the optional **Add to Homebrew** Apple Shortcut. The Shortcut sends a request and finishes; the work happens remotely. The dashboard and workflow logs show the outcome.

## Installing an application from a tap

Replace `YOUR_USER` with the tap owner's GitHub username and `APP` with the cask name. The examples assume a repository named `homebrew-tap`, which Homebrew addresses as `YOUR_USER/tap`.

```bash
brew tap YOUR_USER/tap
brew info --cask YOUR_USER/tap/APP
brew install --cask YOUR_USER/tap/APP
```

A fully qualified install command selects the cask from that tap. Current Homebrew supports trusting an individual cask rather than every item in a third-party tap:

```bash
brew trust --cask YOUR_USER/tap/APP
```

If you trust the entire tap, including future casks and commands, you can instead use:

```bash
brew trust YOUR_USER/tap
```

To manage an installed application:

```bash
brew update
brew upgrade --cask YOUR_USER/tap/APP
brew list --cask --versions APP
brew uninstall --cask YOUR_USER/tap/APP
```

A new upstream release is available to Homebrew once the tap's cask has been updated. As with any third-party tap, review the publisher and software source before installing.

## Creating your own tap

The intended public release is a reusable GitHub repository template. Each copy operates independently under its owner's account. The following describes the setup process; the template has not yet been validated under a second account.

1. Create a repository named `homebrew-tap` under your GitHub account using **Use this template** once template mode is enabled.
2. Enable GitHub Actions and review the workflows' repository permissions. Publishing needs permission to commit generated casks and registry changes to your repository.
3. Configure repository ownership, branch names, and dashboard settings for your account. Owner-independent configuration is still being finalized; check that no destination points to the original tap before publishing.
4. Enable GitHub Pages if you want the read-only dashboard.
5. Submit a compatible GitHub application for qualification, inspect the result, and publish it to your tap.
6. Share your tap and installation commands with users.

For a developer distributing one or more of their own applications, this is the same process as for a personal collection tap. No access to another maintainer's repository is involved.

### Repository components

| Component | Purpose |
| --- | --- |
| `onboard_cask.py` and `.github/workflows/onboard-cask.yml` | Release qualification, cask generation, and publication |
| `Casks/*.rb` | Published cask definitions |
| `casks.json` | Registry of managed applications |
| `onboarding-results.json` | Latest onboarding results |
| `index.html` | Read-only dashboard |
| `maintain_casks.py` and `.github/workflows/maintain-casks.yml` | Release maintenance |
| `remove_cask.py` and `.github/workflows/remove-cask.yml` | Remove casks from the tap |
| `retry_onboarding.py` and `.github/workflows/retry-onboarding.yml` | Recovery from qualifying GitHub runner-capacity failures |

## Adding an application

The onboarding workflow accepts two inputs:

- `repository_url`: the GitHub repository containing the application releases.
- `publish`: `false` to check without publishing, or `true` to publish when qualification succeeds.

The system looks for supported macOS release archives, inspects the application bundle and architecture, checks signing and other qualification requirements, generates a versioned cask, and audits it before publication.

Releases vary. Some projects offer multiple architectures, ZIP and DMG packages, full and slim downloads, or delta updates. Asset selection should be based on the actual distribution and installation requirements, not merely the smallest file. If a release cannot be handled reliably, the workflow records a useful reason rather than silently publishing a questionable cask.

### Optional Apple Shortcut

**Add to Homebrew** offers a quick way for a tap maintainer to submit a GitHub URL from the macOS or iOS Share Sheet. It is not needed by people installing applications.

In Shortcuts:

1. Enable **Show in Share Sheet** and receive URLs.
2. Use **Get URLs from Input**, then **Get Item from List → First Item** to send a single URL.
3. Add a URL action with your own workflow-dispatch endpoint:

   ```text
   https://api.github.com/repos/YOUR_USER/homebrew-tap/actions/workflows/onboard-cask.yml/dispatches
   ```

4. Add **Get Contents of URL** with method `POST` and these headers:

   ```text
   Accept: application/vnd.github+json
   Authorization: Bearer YOUR_FINE_GRAINED_TOKEN
   X-GitHub-Api-Version: 2022-11-28
   ```

5. Use a JSON request body equivalent to:

   ```json
   {
     "ref": "main",
     "inputs": {
       "repository_url": "SHARED_GITHUB_URL",
       "publish": "true"
     }
   }
   ```

   Set `repository_url` to the output of **Get Item from List**, not to the literal example text.

6. Add a short confirmation for a successful request. Submission means the workflow was triggered, not that the cask has been published.

Create a fine-grained GitHub personal access token for **your repository only**, with repository **Actions: Read and write**. Keep it private. Do not include credentials in a publicly shared Shortcut or repository. The Shortcut is optional; GitHub Actions can also be used directly.

## Maintenance and removal

**Maintenance:** The maintenance workflow checks upstream releases and updates supported cask definitions. An updated cask becomes available through the tap, after which Homebrew can upgrade the installed application. An end-to-end automatic version upgrade is still awaiting a live test.

**Removal:** The removal workflow removes a cask and its records from the tap. It does not uninstall applications or delete settings on anyone's Mac.

**Retries:** A separate controller handles identified GitHub-hosted runner-capacity failures. Application errors and audit failures are not capacity failures. Retry limits, cancellation, and idle-runner use remain areas for hardening.

## What has been tested

| Capability | Result |
| --- | --- |
| Submission from Mac and iPhone | Passed |
| GitHub Actions qualification and publication | Passed with VoxtMini |
| Cask, registry, and dashboard updates | Passed |
| Homebrew discovery and installation | Passed with VoxtMini 0.1.2 |
| Installed-version tracking and application launch | Passed |
| Visibility in a Homebrew management app | Observed |
| Automatic release upgrade | Not yet tested end to end |
| Adoption of an existing manual installation | Not yet tested |
| Independent repository-template deployment | Not yet tested |

Ultimate Lemmings was initially packaged manually. Its fresh automated onboarding is being tested separately, including selection among multiple release assets.

## Scope and limitations

- The project targets compatible macOS applications distributed through GitHub releases. Not every repository or release format is supported.
- A generated cask does not certify the application as safe, nor does it imply endorsement by Homebrew or the upstream developer.
- Homebrew adoption of an application installed outside Homebrew is separate from generating its cask.
- GitHub runner availability, API limits, and token expiration can affect automation.
- Public distribution requires a review of the source application's license and redistribution terms.

## Security and ownership

Each tap owner controls their own repository, workflows, and credentials. People who use the template should publish to their own repositories, not to the original project's tap. People who install applications need no maintainer credentials.

Use the least repository permissions that allow the workflows to operate. Review changes that can run with write access, and keep access tokens out of public files and shared Shortcuts. Trust individual third-party casks when possible; whole-tap trust is a broader decision.

## Before the public template release

- Verify fresh onboarding of releases with multiple macOS download options.
- Test a real automatic version update and Homebrew upgrade.
- Finish retry-controller lifecycle improvements.
- Replace hardcoded owner settings with configuration derived from each repository.
- Test setup and publication under an independent GitHub account.
- Select and add an open-source license.

## References

- [Homebrew taps](https://docs.brew.sh/Taps)
- [Homebrew tap trust](https://docs.brew.sh/Tap-Trust)
- [Homebrew cask cookbook](https://docs.brew.sh/Cask-Cookbook)
- [GitHub repository templates](https://docs.github.com/github/creating-cloning-and-archiving-repositories/creating-a-repository-from-a-template)
- [GitHub Actions token permissions](https://docs.github.com/actions/writing-workflows/choosing-what-your-workflow-does/controlling-permissions-for-github_token)

## License

A license will be selected and included before the project is released as a reusable public template.

