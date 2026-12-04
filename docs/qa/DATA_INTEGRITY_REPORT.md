# Data integrity report

## What was checked

| Check | Result |
|-------|--------|
| `runtime/data/saved_accounts.json` parses as a JSON object and is non-empty | Pass. Contents were not printed. |
| `local_store.save` then `load` keeps two keys in a temp file | Pass |
| Local `settle` with one `request_id` charges once | Pass. Balance stayed 70 after a second 30-diamond settle |
| Paid-draw ledger returns the same prize list for one request id | Pass |
| Analytics events drop `token` and `password` | Pass |
| `secrets/certs/server_chain.crt` and `secrets/server_keys/loginapp_priv.pem` exist | Pass |

## What was not checked

- A played session written, process killed, and read back.
- Reconnect of a UDP client.
- Linked RoS_Server API purchases (the API was not called).
- Match result rows after a finished Solo game.
- Two processes writing the same account file.
- Duplicate rewards from a real draw click. The handler mints a new request id per call. Packet dedupe is a different mechanism and was not replayed on a socket.

Account JSON was not modified by these tests. The temp-file test used a throwaway path.
