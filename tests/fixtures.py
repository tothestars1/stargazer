"""Sample `ss` output in the exact shapes this PC prints, with made-up addresses only:
203.0.113.x, 198.51.100.x and 2001:db8:: are reserved for examples, 192.168.1.x is a generic LAN."""

SS_ALL = """\
tcp   ESTAB      0      0      192.168.1.20:53772    203.0.113.10:443   users:(("firefox",pid=4242,fd=115)) cubic wscale:7,7 rto:204 rtt:20.5/3.1 mss:1448 cwnd:10 bytes_sent:452 bytes_acked:453 bytes_received:5121 segs_out:12 segs_in:14 send 5.65Mbps lastsnd:1200 pacing_rate 11.3Mbps delivered:4 app_limited rcv_space:14480 minrtt:19.8 snd_wnd:65535
tcp   ESTAB      0      0      [2001:db8::20]:39170  [2001:db8:1::5]:443  users:(("spotify",pid=9635,fd=125)) cubic wscale:9,7 bytes_sent:1200 bytes_acked:1201 bytes_received:88000
udp   ESTAB      0      0      192.168.1.20:41900    198.51.100.7:443   users:(("Discord",pid=15623,fd=22))
udp   ESTAB      0      0      192.168.1.20%wlan0:68  192.168.1.1:67
tcp   ESTAB      0      0      127.0.0.1:5679        127.0.0.1:45412    users:(("n8n task-runner",pid=6657,fd=18)) cubic bytes_acked:90 bytes_received:300
tcp   ESTAB      0      0      127.0.0.1:45412       127.0.0.1:5679     users:(("n8n",pid=6600,fd=30)) cubic bytes_acked:300 bytes_received:90
tcp   TIME-WAIT  0      0      192.168.1.20:50000    203.0.113.11:443
tcp   SYN-SENT   0      1      192.168.1.20:50002    203.0.113.12:443   users:(("curl",pid=777,fd=5)) cubic rto:1000 mss:524 cwnd:1
tcp   ESTAB      0      0      [::ffff:192.168.1.20]:22  [::ffff:203.0.113.50]:61000 users:(("sshd",pid=900,fd=4)) cubic bytes_sent:10 bytes_received:20
tcp   ESTAB      0      0      192.168.1.20:41000    203.0.113.20:3724  users:(("wineserver",pid=500,fd=80),("WoW.exe",pid=501,fd=90)) cubic bytes_acked:10 bytes_received:20
udp   UNCONN     0      0      *:27036               *:*                users:(("steam",pid=3000,fd=50))
udp   UNCONN     0      0      224.0.0.251:5353      0.0.0.0:*          users:(("steam",pid=3000,fd=60))
udp   UNCONN     0      0      [fe80::1]%wlan0:546   [::]:*
tcp   LISTEN     0      4096   127.0.0.53%lo:53      0.0.0.0:*
udp   UNCONN     0      0      127.0.0.53%lo:53      0.0.0.0:*
tcp   LISTEN     0      50     0.0.0.0:57621         0.0.0.0:*          users:(("spotify",pid=9635,fd=100)) cubic cwnd:10
udp   UNCONN     0      0      0.0.0.0:57621         0.0.0.0:*          users:(("spotify",pid=9635,fd=101))
tcp   LISTEN     0      4096   0.0.0.0:27036         0.0.0.0:*          users:(("steam",pid=3000,fd=51))
tcp   LISTEN     0      4096   127.0.0.1:11434       0.0.0.0:*
tcp   LISTEN     0      4096   [::1]:631             [::]:*
tcp   LISTEN     0      4096   127.0.0.1:631         0.0.0.0:*
udp   UNCONN     0      0      0.0.0.0:45000         0.0.0.0:*          users:(("firefox",pid=4242,fd=99))
tcp   LISTEN     0      511    [::]:8080             [::]:*             users:(("python3",pid=1234,fd=3))
tcp   LISTEN     0      511    0.0.0.0:8080          0.0.0.0:*          users:(("python3",pid=1234,fd=4))
tcp   LISTEN     0      5      127.0.0.1:5679        0.0.0.0:*          users:(("n8n task-runner",pid=6657,fd=10))
tcp   LISTEN     0      128    0.0.0.0:22            0.0.0.0:*
"""

PROC_DEV = """\
Inter-|   Receive                                                |  Transmit
 face |bytes    packets errs drop fifo frame compressed multicast|bytes    packets errs drop fifo colls carrier compressed
    lo: 5000000    1000    0    0    0     0          0         0  5000000    1000    0    0    0     0       0          0
enp1s0: 1000000     900    0    0    0     0          0         0   200000     800    0    0    0     0       0          0
wlan0:  3000000    2000    0    0    0     0          0         0   400000    1500    0    0    0     0       0          0
docker0: 9000000   100    0    0    0     0          0         0  9000000     100    0    0    0     0       0          0
"""
