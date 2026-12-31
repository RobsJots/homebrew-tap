cask "voxtmini" do
  version "0.1.4"
  sha256 "663704f5ad5dcfe8b5768d17d8cd1449e1b47e8d5a1b88bce978bf8202293275"

  url "https://github.com/hehehai/VoxtMini/releases/download/v#{version}/VoxtMini.#{version}.arm64.dmg"
  name "VoxtMini"
  desc "Voice input for macOS on local models: transcribe, translate and rewrite in any app. The successor of Voxt."
  homepage "https://github.com/hehehai/VoxtMini"

  depends_on arch: :arm64
  app "VoxtMini.app"
end
