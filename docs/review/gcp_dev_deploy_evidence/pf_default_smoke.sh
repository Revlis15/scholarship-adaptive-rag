#!/usr/bin/env bash
# Final-acceptance smoke of the DEFAULT (HUST-pending) revisions through IAM with the owner's
# identity token (kept in a header, never printed). Prints status codes and booleans only; the
# Google redirect is checked for host and redirect_uri, and its query string is not printed.
WEB=https://scholarlens-web-799956999127.asia-southeast1.run.app
API=https://scholarlens-api-799956999127.asia-southeast1.run.app
T=$(gcloud --account=nguyenxnghia151@gmail.com auth print-identity-token 2>/dev/null)
H="Authorization: Bearer $T"
J=$(mktemp)
home=$(curl -s -H "$H" "$WEB/")
echo "home_status=$(curl -s -o /dev/null -w '%{http_code}' -H "$H" "$WEB/")"
echo "home_pending_empty_state=$(grep -c 'Dữ liệu chương trình đang được cập nhật' <<<"$home")"
echo "home_no_synthetic=$([ "$(grep -cE 'SYNTHETIC|SYN-DOC|SYN-EX' <<<"$home")" = 0 ] && echo true || echo false)"
echo "home_no_hust_records=$([ "$(grep -cE 'HUST-0[0-9]{2}|DOC-0[0-9]{2}' <<<"$home")" = 0 ] && echo true || echo false)"
echo "home_signin_button=$(grep -c 'data-a="signin"' <<<"$home")"
echo "health=$(curl -s -o /dev/null -w '%{http_code}' -H "$H" "$WEB/api/health")"
echo "providers_google=$(curl -s -H "$H" "$WEB/api/auth/providers" | grep -c '"google"')"
csrf=$(curl -s -c "$J" -H "$H" "$WEB/api/auth/csrf" | sed -E 's/.*"csrfToken":"([^"]+)".*/\1/')
loc=$(curl -s -o /dev/null -w '%{redirect_url}' -b "$J" -c "$J" -H "$H" -H "Content-Type: application/x-www-form-urlencoded" \
  -H "Origin: $WEB" --data-urlencode "csrfToken=$csrf" --data-urlencode "callbackUrl=$WEB/" --data-urlencode "json=true" "$WEB/api/auth/signin/google")
if [ -z "$loc" ]; then
  loc=$(curl -s -b "$J" -H "$H" -H "Content-Type: application/x-www-form-urlencoded" -H "Origin: $WEB" \
    --data-urlencode "csrfToken=$csrf" --data-urlencode "callbackUrl=$WEB/" --data-urlencode "json=true" "$WEB/api/auth/signin/google" | sed -E 's/.*"url":"([^"]+)".*/\1/')
fi
echo "signin_google_host=$(sed -E 's#^https://([^/]+)/.*#\1#' <<<"$loc")"
echo "signin_redirect_uri_ok=$(grep -c 'redirect_uri=https%3A%2F%2Fscholarlens-web-799956999127.asia-southeast1.run.app%2Fapi%2Fauth%2Fcallback%2Fgoogle' <<<"$loc")"
echo "signin_pkce_state=$(grep -c 'code_challenge=' <<<"$loc")/$(grep -c 'state=' <<<"$loc")"
echo "chat_unavailable_503=$(curl -s -o /dev/null -w '%{http_code}' -H "$H" -H "Origin: $WEB" -H 'Content-Type: application/json' -d '{"message":"x"}' "$WEB/api/chat")"
echo "api_health=$(curl -s -o /dev/null -w '%{http_code}' -H "$H" "$API/health")"
echo "api_ready=$(curl -s -H "$H" "$API/ready")"
echo "api_answer_absent=$(curl -s -o /dev/null -w '%{http_code}' -H "$H" -H 'Content-Type: application/json' -d '{"query":"x"}' "$API/api/v1/answer")"
echo "anon_web=$(curl -s -o /dev/null -w '%{http_code}' "$WEB/api/health") anon_api=$(curl -s -o /dev/null -w '%{http_code}' "$API/health")"
rm -f "$J"
