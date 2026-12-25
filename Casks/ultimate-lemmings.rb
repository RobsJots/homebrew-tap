cask "ultimate-lemmings" do
  version "3.5"
  sha256 "c0ddf4193405fcec7fd8110ebb221c54f7d64d7cd119bee6e10b63be43422f59"

  url "https://github.com/ErikVeland/Lemmings/releases/download/v#{version}/UltimateLemmings-#{version}-build131-slim.zip"
  name "Ultimate Lemmings"
  desc "Lemmings game for macOS"
  homepage "https://github.com/ErikVeland/Lemmings"

  livecheck do
    url :url
    regex(/^v?(\d+(?:\.\d+)+)$/i)
  end

  auto_updates true

  app "Ultimate Lemmings.app"
end
