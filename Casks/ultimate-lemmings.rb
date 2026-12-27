cask "ultimate-lemmings" do
  version "3.6"
  sha256 "110c045d56107acf13695606ca00ef0248cdf3a5dde6563d524a5d09b03b2ef8"

  url "https://github.com/ErikVeland/Lemmings/releases/download/v#{version}/UltimateLemmings-#{version}-build132-slim.zip"
  name "Ultimate Lemmings"
  desc "macOS application"
  homepage "https://github.com/ErikVeland/Lemmings"

  app "Ultimate Lemmings.app"
end
