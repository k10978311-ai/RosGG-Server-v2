# Network analysis

The gate was not started, so there is no packet capture, loss rate, or client RTT from this pass.

| Item | Result |
|------|--------|
| `python -u main.py` listeners | Pass. TCP 80, 443, 8080, 20001, 25000 and UDP 20001, 25000. Localhost TCP connect succeeded |
| DNS UDP 53 | Pass. Process logged the redirect list, then `stop.cmd` released the port |
| `stop.cmd` | Pass. All six ports were closed afterward |
| Phone to 192.168.180.137 | Fail to connect. Ping lost, TCP 80 timeout. PC Wi-Fi address is 192.168.180.137. Phone swlan0 is 192.168.180.23 |
| Client sequence dedupe | Present in code. Not replayed with a real datagram |
| Two clients | Not run |

`analytics` can store a `network.*` event if a caller records one. Nothing in the socket loop records latency today. That is deliberate: the collector is a memory deque, and the UDP path was not given a per-packet write.
