#!/bin/sh
# Alertmanager entrypoint: send alerts to Telegram when it is configured, otherwise keep the local UI receiver.
set -eu
token=/run/secrets/telegram_bot_token
config=/etc/alertmanager/alertmanager.yml
chat="${TELEGRAM_CHAT_ID:-}"
if [ -s "$token" ] || [ -n "$chat" ]; then
  if [ ! -s "$token" ] || [ -z "$chat" ]; then
    echo "Set both TELEGRAM_CHAT_ID and TELEGRAM_BOT_TOKEN_FILE_HOST, or neither" >&2
    exit 1
  fi
  digits="${chat#-}"
  case "$digits" in
    '' | *[!0-9]*) echo "TELEGRAM_CHAT_ID must be a numeric chat ID" >&2; exit 1 ;;
  esac
  sed "s/__TELEGRAM_CHAT_ID__/$chat/" /etc/alertmanager/alertmanager.telegram.yml > /alertmanager/rendered.yml
  config=/alertmanager/rendered.yml
  echo "Alertmanager: sending alerts to Telegram chat $chat"
else
  echo "Alertmanager: Telegram not configured, alerts stay in the local UI"
fi
exec /bin/alertmanager --config.file="$config" --storage.path=/alertmanager
