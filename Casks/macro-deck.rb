cask "macro-deck" do
  version "3.1.3"
  sha256 "79768887a4b8ae1773e8ee4e390574a0c630c1ffbd34f9be1649fb039fb2834a"

  url "https://github.com/Macro-Deck-App/Macro-Deck/releases/download/v#{version}/Macro.Deck_#{version}_aarch64.dmg"
  name "Macro Deck"
  desc "The open-source macro pad with customizable widgets, powerful integrations and a secure plugin ecosystem."
  homepage "https://github.com/Macro-Deck-App/Macro-Deck"

  depends_on arch: :arm64
  app "Macro Deck.app"
end
