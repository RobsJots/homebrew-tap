cask "voxtmini" do
  version "0.1.3"
  sha256 "115f19f8c84e4ae0ba50de4ae9f8403e191619aedccee600d07eef2a4bef187c"

  url "https://github.com/hehehai/VoxtMini/releases/download/v#{version}/VoxtMini.#{version}.arm64.dmg"
  name "VoxtMini"
  desc "Voice input for macOS on local models: transcribe, translate and rewrite in any app. The successor of Voxt."
  homepage "https://github.com/hehehai/VoxtMini"

  depends_on arch: :arm64
  app "VoxtMini.app"
end
