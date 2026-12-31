# GitHub-to-Homebrew Tap Automation

I like finding useful Mac apps on GitHub. What I don't like is keeping a separate mental list of where I found them, how I installed them, and whether somebody has released an update.

So I built a way to bring more of those apps into Homebrew, without making packaging and maintenance another hobby.

**[Explore my live Homebrew dashboard](https://robsjots.github.io/homebrew-tap/)** · **[Browse the repository](https://github.com/RobsJots/homebrew-tap)**

## Less busywork, more useful software

I made an **Add to Homebrew** Shortcut for iOS and macOS so I can start onboarding an app without opening GitHub Actions or typing commands.

When I find an app I want to manage, I share its GitHub repository straight from the project's main code page using Apple's Share Sheet. The Shortcut uses my personal GitHub access token to trigger my tap's onboarding workflow. I don't have to hunt through the project's releases, and it works just as well on my iPhone when I'm out as it does at my Mac.

**GitHub Actions then takes over:**

- **Finds the right release:** Inspects the project's GitHub releases and checks that the application and download are suitable.
- **Builds the cask:** Generates and validates the Homebrew definition, then publishes a qualifying result to my tap.
- **Monitors releases:** Checks upstream releases hourly, with an independent Cloudflare scheduler providing another hourly trigger.
- **Maintains the tap:** Runs scheduled maintenance every six hours and updates casks when supported new releases qualify.
- **Retries runner hiccups:** Retries eligible GitHub runner-capacity failures without mistaking application or validation failures for runner problems.
- **Reports activity:** Records additions, updates, failures, and maintenance results for the dashboard.
- **Builds the Sparkle Command Line Interface (CLI):** Automatically builds and packages the CLI from the latest official Sparkle release (more on that later).

<u>In short:</u>  
**Find an application → Share its GitHub repository → Shortcut authenticates and triggers onboarding → GitHub Actions takes over.**

The work runs through GitHub Actions. My Mac doesn't need to stay on to watch releases or generate casks.

**Current scope:** GitHub-hosted macOS applications compatible with **Apple Silicon**, distributed as **DMG** or **ZIP** downloads. Not every release is packaged the same way, and qualification can reject an unsuitable one.

## The dashboard

[**Open my dashboard →**](https://robsjots.github.io/homebrew-tap/)

The dashboard is a live view of my tap: what's managed, what's newly added or recently updated, what needs attention, and how maintenance and the Sparkle CLI build are doing. You can follow developer repositories and see the results without digging through workflow logs.

The longer-term idea is that someone running their own copy could have the same kind of dashboard for their applications.

## Try the tap as a proof of concept

If you're curious whether Homebrew can handle an app from a personal tap, try one of the casks listed on [my dashboard](https://robsjots.github.io/homebrew-tap/).

Add my tap and inspect your chosen cask:

```sh
brew tap robsjots/tap
brew info --cask robsjots/tap/CASK_NAME
```

### Install your chosen cask

**Note:** Homebrew 6 requires trust for third-party casks. Installing one by its fully qualified name automatically grants that trust, but you can also explicitly trust an individual cask or the entire tap.

**Install directly, trusting only the selected cask:**

```sh
brew install --cask robsjots/tap/CASK_NAME
```

**Or**

Explicitly trust an individual cask or the entire tap:

```sh
# Trust one cask
brew trust --cask robsjots/tap/CASK_NAME

# Or trust the entire tap
brew trust robsjots/tap
```

**Install with:**

```sh
brew install --cask robsjots/tap/CASK_NAME
```

Then, when a qualifying new release is published to the tap, the usual Homebrew update and upgrade process can pick it up:

```sh
brew update
brew upgrade --cask robsjots/tap/CASK_NAME
```

Compatible Homebrew management apps (I use [Brasseur](https://github.com/dorianbayart/brasseur)) can also show and manage casks installed this way. That's the point of the demonstration: a GitHub app can become part of the same workflow as the rest of your Homebrew software. You're welcome to keep using my tap, but my larger aim is to make it practical to run your own.

## For independent developers

**If you're publishing one macOS app or a whole collection, a personal Homebrew tap gives you a distribution route you control, with a familiar install and update experience for your users and less repetitive release work for you.**

You can keep publishing your application through GitHub Releases while a separate tap supplies the Homebrew cask. That means users can install through Homebrew instead of finding the right download on every release, and new qualifying versions can flow into the tap without rebuilding the cask by hand each time.

There's no requirement to get an app accepted into Homebrew's main catalog before distributing it through your own tap. You can support multiple applications, keep the releases under your control, and offer the same familiar Homebrew install and update experience.

The direction for this repository is a forkable, owner-configurable template: your account, your tap, your applications, your workflows, and your dashboard.

My implementation is running now; the independent template setup and its documentation are still being finalized.

## Sparkle and Hammerspoon 2 on my Mac

Homebrew is only part of my update setup.

Plenty of Mac apps use **[Sparkle](https://sparkle-project.org/)** for their own updates, and I wanted a reliable way to keep those applications current alongside everything I manage through Homebrew.

For Sparkle-enabled applications, especially ones I leave running, like [Hammerspoon 2](https://github.com/Hammerspoon/Hammerspoon2) and [Dimble](https://github.com/fif7y/dimble), I've found that macOS's automatic-update settings don't always result in timely updates.

Rather than install Xcode and give up a substantial chunk of disk space just to build one utility, I have GitHub Actions retrieve the official Sparkle source and build only the CLI I need. It packages the result and publishes it as a GitHub Release in my tap repository, where I can keep track of new builds and update my local copy.

To bring those updates and Homebrew management together, I've built three complementary Hammerspoon 2 modules.

The **Sparkle Update Manager** uses that CLI to find installed apps that use Sparkle, check their update feeds, and install available updates on a regular schedule.  
It also supports release-channel choices, including betas, when I want something newer than the stable release.  
The manager checks my published CLI releases too, so I can update the tool itself separately from the apps it manages.

The **Homebrew Tap Manager** gives me local controls for my tap.  
From my Mac, I can install newly onboarded casks without opening Terminal, uninstall tap-managed applications, or trigger the GitHub workflow that removes a managed cask from my repository.  
Uninstalling an app locally and removing its published cask are separate actions.

The **Homebrew Cask Sync Agent** watches for application updates, whether they come directly through Sparkle or through my Sparkle Update Manager.  
When an application's version changes, the agent synchronizes Homebrew's local installation records. This keeps Homebrew management apps informed of the installed version, so they can recognize and offer a subsequent stable release even when I've been running a beta.

<u>In practice:</u>  
**Sparkle updates an application → the sync agent detects the version change → Homebrew's local records are reconciled → later Homebrew upgrades can work from an accurate installed-version record.**

## Where this is going

The tap, dashboard, onboarding, release monitoring, and maintenance are working parts of my setup. The independent Cloudflare-to-GitHub dispatch has also been tested. I'm continuing to refine compatibility, resilience, and the owner-independent template so others can run their own version without inheriting my configuration.

The goal hasn't changed: find good software, add it with minimal fuss, and spend less time babysitting updates.

## Useful links

- [My live dashboard](https://robsjots.github.io/homebrew-tap/)
- [Homebrew taps](https://docs.brew.sh/Taps)
- [Homebrew cask documentation](https://docs.brew.sh/Cask-Cookbook)
- [GitHub Actions](https://docs.github.com/en/actions)
- [GitHub repository templates](https://docs.github.com/en/repositories/creating-and-managing-repositories/creating-a-template-repository)
- [Sparkle](https://sparkle-project.org/)
- [Hammerspoon 2](https://github.com/Hammerspoon/Hammerspoon2)
- [Dimble](https://github.com/fif7y/dimble)
- [Brasseur](https://github.com/dorianbayart/brasseur)
