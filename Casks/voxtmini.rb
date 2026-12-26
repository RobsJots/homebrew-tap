cask "voxtmini" do
  version "0.1.2"
  sha256 "1a6b3177f21dfcceb5a4027937b7feef9624b405091b99513a1e25c4401ace20"

  url "https://github.com/hehehai/VoxtMini/releases/download/v#{version}/VoxtMini.#{version}.arm64.dmg"
  name "VoxtMini"
  desc "Voice input for macOS on local models: transcribe, translate and rewrite in any app. The successor of Voxt."
  homepage "https://github.com/hehehai/VoxtMini"

  depends_on arch: :arm64
  app "VoxtMini.app"
end
