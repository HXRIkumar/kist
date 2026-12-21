#!/usr/bin/env bash
# Ask for each key with hidden input and store it in .env, which git ignores. Enter skips a key.
#   scripts/keys.sh                      asks for all of them
#   scripts/keys.sh SARVAM_API_KEY ...   asks only for these
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
touch .env
chmod 600 .env

only=" $* "

ask() { # name, what it is for, hidden|shown
  local name=$1 why=$2 value
  if [ "$only" != "  " ] && [[ "$only" != *" $name "* ]]; then return; fi
  if grep -q "^${name}=." .env; then
    printf '\n%s is already set. Enter keeps it.' "$name"
  fi
  printf '\n%s\n  %s\n  > ' "$name" "$why"
  if [ "$3" = hidden ]; then read -rs value; echo; else read -r value; fi
  value=$(printf %s "$value" | tr -d '[:space:]')
  if [ -z "$value" ]; then echo "  skipped"; return; fi
  local starts=""
  case "$name" in
    OPENAI_API_KEY) starts="sk-" ;;
    SARVAM_API_KEY) starts="sk_" ;;
    LIVEKIT_URL) starts="wss://" ;;
    LIVEKIT_API_KEY) starts="API" ;;
  esac
  if [[ "$value" != "$starts"* ]]; then
    echo "  That is not it: this one starts with $starts. Use the Copy button on the website, then Cmd+V here."
    ask "$@"
    return
  fi
  { grep -v "^${name}=" .env || true; } > .env.tmp
  printf '%s=%s\n' "$name" "$value" >> .env.tmp
  mv .env.tmp .env
  echo "  saved"
}

echo "Keys are saved to $(pwd)/.env and nowhere else. What you paste stays hidden. Enter skips."
ask OPENAI_API_KEY "Needed. The model that runs the call. https://platform.openai.com/api-keys" hidden
ask SARVAM_API_KEY "Strongly wanted. Hinglish speech in and out, free starting credit. https://dashboard.sarvam.ai" hidden
ask DEEPGRAM_API_KEY "Optional. A second speech model to compare, free credit. https://console.deepgram.com" hidden
ask LIVEKIT_URL "Optional, for the public link only. wss://... from https://cloud.livekit.io" shown
ask LIVEKIT_API_KEY "Optional, same page." hidden
ask LIVEKIT_API_SECRET "Optional, same page." hidden
echo
echo "Done. Set now: $(sed -n 's/^\([A-Z_]*\)=..*/\1/p' .env | tr '\n' ' ')"
