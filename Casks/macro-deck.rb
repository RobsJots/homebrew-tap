cask "macro-deck" do
  version "3.1.2"
  sha256 "9441ae5f584e2ae47f3e79578211f6fc5dbb0348746824fb31b94996c7096cce"

  url "https://github.com/Macro-Deck-App/Macro-Deck/releases/download/v#{version}/Macro.Deck_#{version}_aarch64.dmg"
  name "Macro Deck"
  desc "The open-source macro pad with customizable widgets, powerful integrations and a secure plugin ecosystem."
  homepage "https://github.com/Macro-Deck-App/Macro-Deck"

  depends_on arch: :arm64
  app "Macro Deck.app"
end
