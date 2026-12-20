#!/bin/zsh
# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
# Genere les derives du logo Maz CryptoBot (robot recadre, favicons, icone Dock) avec sips.
# Sources : frontend/public/brand/logo-full-transparent.png (500 px) et logo-full-dark.png (1254 px).
set -e
cd "${0:A:h}/.."
brand=public/brand
work=$(mktemp -d)

# robot seul, fond transparent (barre du haut) : carre de 300 px dans la source de 500 px
sips -c 300 300 --cropOffset 50 102 "$brand/logo-full-transparent.png" --out "$work/mark.png" >/dev/null
sips -z 128 128 "$work/mark.png" --out "$brand/logo-mark-128.png" >/dev/null
sips -z 64 64 "$work/mark.png" --out "$brand/logo-mark-64.png" >/dev/null

# robot sur fond marine (favicons, icone) : carre de 700 px dans la source de 1254 px
sips -c 700 700 --cropOffset 150 282 "$brand/logo-full-dark.png" --out "$work/mark-dark.png" >/dev/null
sips -z 180 180 "$work/mark-dark.png" --out "$brand/apple-touch-icon.png" >/dev/null
sips -z 32 32 "$work/mark-dark.png" --out "$brand/favicon-32.png" >/dev/null
sips -z 16 16 "$work/mark-dark.png" --out "$brand/favicon-16.png" >/dev/null
sips -z 1024 1024 "$work/mark-dark.png" --out "$work/icon-1024.png" >/dev/null

# icone de l'app Dock
iconset="$work/AppIcon.iconset"
mkdir -p "$iconset"
for size in 16 32 64 128 256 512; do
  sips -z $size $size "$work/icon-1024.png" --out "$iconset/icon_${size}x${size}.png" >/dev/null
  double=$((size * 2))
  sips -z $double $double "$work/icon-1024.png" --out "$iconset/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns "$iconset" -o ../infra/macos/AppIcon.icns
rm -rf "$work"
echo "Derives du logo generes dans $brand et infra/macos/AppIcon.icns"
