# Quick Start Guide — HTTP Proxy Server with Caching

This guide summarizes building and running the simplified **HTTP Proxy Server with Caching** in **WSL / Ubuntu** and across **three laptops**.

---

## 1. Build Backend (Laptop 2 — Proxy Server)

```bash
cd /mnt/c/Users/janag/Documents/LAB_4/minor-project/backend
make clean
make
```

This builds `backend/bin/proxy_server`.

---

## 2. Run Unit & Integration Tests

```bash
cd /mnt/c/Users/janag/Documents/LAB_4/minor-project/backend
make test
python3 ../scripts/integration_test.py
```

---

## 3. Run the Three-Laptop Demo

- **Laptop 3 (Origin Server, `0.0.0.0:9000`):**
  ```bash
  cd origin-server
  python3 server.py 9000
  ```
- **Laptop 2 (Proxy Server, `0.0.0.0:8080`):**
  ```bash
  cd /mnt/c/Users/janag/Documents/LAB_4/minor-project/backend
  ./bin/proxy_server -p 8080 --origin-host <LAPTOP3_IP> --origin-port 9000
  ```
- **Laptop 1 (Client):**
  ```bash
  # 1st request -> X-Proxy-Cache: MISS (logged on Laptop 3)
  curl -i http://<LAPTOP2_IP>:8080/hello

  # 2nd request -> X-Proxy-Cache: HIT (NOT logged on Laptop 3)
  curl -i http://<LAPTOP2_IP>:8080/hello
  ```

Open `http://<LAPTOP2_IP>:8080/` in any browser to view the live dashboard, send test GET requests, or clear the cache.
