cask "desktoprug" do
  version "1.0.1"
  sha256 "58eff534debc3df5eaa3f6c3fa4b60704ba54f26b1334b51efef3fe3a7d0668d"

  url "https://github.com/t42ji2ji/desktop-rug/releases/download/v#{version}/DesktopRug.dmg"
  name "DesktopRug"
  desc "A soft, heavy rug for the Mac desktop — sweep the mess under it, with cats."
  homepage "https://github.com/t42ji2ji/desktop-rug"

  depends_on arch: :arm64
  app "DesktopRug.app"
end
