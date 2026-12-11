#!/bin/sh
# Alertmanager entrypoint: send alerts to Telegram and/or email when configured, otherwise keep the local UI receiver.
set -eu
dir=/etc/alertmanager
out=/alertmanager/rendered.yml
token=/run/secrets/telegram_bot_token
chat="${TELEGRAM_CHAT_ID:-}"
email_to="${ALERT_EMAIL_TO:-}"
fail() { echo "$1" >&2; exit 1; }
matches() { printf '%s' "$2" | grep -Eq "$3" || fail "$1 is missing or invalid"; }

telegram=0
if [ -s "$token" ] || [ -n "$chat" ]; then
  [ -s "$token" ] && [ -n "$chat" ] || fail "Set both TELEGRAM_CHAT_ID and TELEGRAM_BOT_TOKEN_FILE_HOST, or neither"
  matches TELEGRAM_CHAT_ID "$chat" '^-?[0-9]+$'
  telegram=1
fi

email=0
if [ -n "$email_to" ]; then
  address='[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+'
  matches ALERT_EMAIL_TO "$email_to" "^$address(,$address)*\$"
  matches SMTP_FROM "${SMTP_FROM:-}" "^$address\$"
  matches SMTP_HOST "${SMTP_HOST:-}" '^[A-Za-z0-9.-]+$'
  matches SMTP_PORT "${SMTP_PORT:-}" '^[0-9]+$'
  user="${SMTP_USER:-}"
  if [ -n "$user" ]; then
    matches SMTP_USER "$user" '^[A-Za-z0-9@._+-]+$'
    [ -n "${SMTP_PASSWORD:-}" ] || fail "SMTP_PASSWORD is missing"
    password="$SMTP_PASSWORD"
    # Gmail shows app passwords in groups of four; the spaces are not part of the password.
    if [ "$SMTP_HOST" = smtp.gmail.com ]; then password=$(printf '%s' "$password" | tr -d ' '); fi
    (umask 077; printf '%s' "$password" > /alertmanager/smtp_password)
  fi
  tls=false
  if [ "${SMTP_STARTTLS:-false}" = true ]; then tls=true; fi
  email=1
fi

if [ "$telegram" = 0 ] && [ "$email" = 0 ]; then
  echo "Alertmanager: no Telegram or email configured, alerts stay in the local UI"
  exec /bin/alertmanager --config.file="$dir/alertmanager.yml" --storage.path=/alertmanager
fi

{
  cat <<'YAML'
route:
  receiver: team
  group_by: [alertname, service]
  group_wait: 30s
  group_interval: 5m
  repeat_interval: 4h
receivers:
  - name: team
YAML
  if [ "$telegram" = 1 ]; then
    sed "s/__TELEGRAM_CHAT_ID__/$chat/" "$dir/alertmanager-telegram.yml"
  fi
  if [ "$email" = 1 ]; then
    sed -e "s/__ALERT_EMAIL_TO__/$email_to/" -e "s/__SMTP_FROM__/$SMTP_FROM/" \
      -e "s/__SMTP_HOST__/$SMTP_HOST/" -e "s/__SMTP_PORT__/$SMTP_PORT/" \
      -e "s/__SMTP_USER__/$user/" -e "s/__REQUIRE_TLS__/$tls/" "$dir/alertmanager-email.yml" |
      if [ -n "$user" ]; then cat; else grep -v 'auth_'; fi
  fi
} > "$out"
[ "$telegram" = 1 ] && echo "Alertmanager: sending alerts to Telegram chat $chat"
[ "$email" = 1 ] && echo "Alertmanager: sending alerts by email to $email_to"
exec /bin/alertmanager --config.file="$out" --storage.path=/alertmanager
