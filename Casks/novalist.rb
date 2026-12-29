cask "novalist" do
  version "3.9.0"
  sha256 "96d145955bc511cdde83f0b7493498e42798a8fac60fd9cc07a4b235f308c0f7"

  url "https://github.com/Novalist-Project/novalist-official/releases/download/v#{version}/novalist-macos-arm64.dmg"
  name "Novalist"
  desc "Novalist — a desktop novel-writing application for authors who want to stay organized. Free, open source, and "
  homepage "https://github.com/Novalist-Project/novalist-official"

  depends_on arch: :arm64
  app "Novalist.app"
end
