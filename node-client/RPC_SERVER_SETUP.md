# 🌐 RPC Server in Network Nodes - Setup Guide

## 🎯 Overview

Each network node can run its own Polygon RPC server, providing **decentralized RPC access** without needing a separate server!

**Benefits:**
- ✅ No separate RPC server needed
- ✅ Distributed across all nodes
- ✅ Automatic load balancing
- ✅ More resilient (if one node down, others work)
- ✅ Free (uses existing node infrastructure)

---

## 🚀 Quick Setup

### Step 1: Enable RPC Server

Add to your node's `.env` file:

```env
# Enable RPC server
ENABLE_RPC_SERVER=true

# RPC server port (default: 8545)
RPC_SERVER_PORT=8545

# RPC server host (default: 0.0.0.0 - all interfaces)
RPC_SERVER_HOST=0.0.0.0

# Upstream RPC URL (optional - uses POLYGON_RPC_URL if not set)
RPC_UPSTREAM_URL=https://polygon-rpc.com

# Or use testnet
POLYGON_TESTNET_RPC_URL=https://rpc.ankr.com/polygon_amoy
```

### Step 2: Start Node

```bash
cd app_nodes/node-client
python src/main.py
```

You should see:
```
✅ RPC Server started on 0.0.0.0:8545
   Upstream: https://polygon-rpc.com
```

### Step 3: Test RPC Server

```bash
# Test from another machine
curl -X POST http://your-node-ip:8545 \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","method":"eth_blockNumber","params":[],"id":1}'
```

---

## 📋 Configuration Options

### Basic Configuration

```env
# Enable/disable RPC server
ENABLE_RPC_SERVER=true

# Port (default: 8545)
RPC_SERVER_PORT=8545

# Host (default: 0.0.0.0)
RPC_SERVER_HOST=0.0.0.0
```

### Upstream RPC

The RPC server proxies requests to an upstream RPC. You can configure:

```env
# Option 1: Use specific upstream
RPC_UPSTREAM_URL=https://polygon-rpc.com

# Option 2: Use mainnet RPC
POLYGON_RPC_URL=https://polygon-rpc.com

# Option 3: Use testnet RPC
POLYGON_TESTNET_RPC_URL=https://rpc.ankr.com/polygon_amoy
```

**Priority:**
1. `RPC_UPSTREAM_URL` (if set)
2. `POLYGON_RPC_URL` (if set)
3. `POLYGON_TESTNET_RPC_URL` (if set)
4. Default: `https://polygon-rpc.com`

---

## 🔧 How It Works

### Architecture

```
User/Application
    │
    ├─→ Node 1 RPC (Port 8545) ──→ Upstream RPC ──→ Polygon
    ├─→ Node 2 RPC (Port 8545) ──→ Upstream RPC ──→ Polygon
    ├─→ Node 3 RPC (Port 8545) ──→ Upstream RPC ──→ Polygon
    └─→ Node 4 RPC (Port 8545) ──→ Upstream RPC ──→ Polygon
```

### Supported RPC Methods

The RPC server supports standard JSON-RPC methods:

- ✅ `eth_blockNumber` - Get latest block number
- ✅ `eth_getBlockByNumber` - Get block by number
- ✅ `eth_getBalance` - Get account balance
- ✅ `eth_getTransactionCount` - Get nonce
- ✅ `eth_sendRawTransaction` - Send transaction
- ✅ `eth_getTransactionReceipt` - Get transaction receipt
- ✅ `eth_call` - Call contract method
- ✅ `eth_estimateGas` - Estimate gas
- ✅ `eth_gasPrice` - Get gas price
- ✅ `eth_getCode` - Get contract code
- ✅ `net_version` - Get chain ID
- ✅ `eth_chainId` - Get chain ID
- ✅ `web3_clientVersion` - Get client version

---

## 🌐 Using Node RPC in Your Application

### Update Backend Configuration

```env
# Use node RPCs (comma-separated)
POLYGON_RPC_URL=http://node1-ip:8545
POLYGON_RPC_FALLBACKS=http://node2-ip:8545,http://node3-ip:8545,http://node4-ip:8545,https://polygon-rpc.com
```

### Update Frontend

```typescript
// Use node RPCs
const RPC_ENDPOINTS = [
  'http://node1-ip:8545',
  'http://node2-ip:8545',
  'http://node3-ip:8545',
  'https://polygon-rpc.com' // Fallback
];
```

### MetaMask Configuration

Users can add node RPCs to MetaMask:
1. Open MetaMask
2. Settings → Networks → Add Network
3. Network Name: `AIForge Node 1`
4. RPC URL: `http://your-node-ip:8545`
5. Chain ID: `137` (Polygon mainnet) or `80002` (Amoy testnet)

---

## 🔒 Security Considerations

### Firewall Rules

If exposing RPC publicly, consider:

1. **Rate Limiting** - Add rate limiting to prevent abuse
2. **Authentication** - Add API key authentication (future feature)
3. **HTTPS** - Use reverse proxy (nginx) with SSL
4. **IP Whitelist** - Restrict access to known IPs

### Example: Nginx Reverse Proxy with SSL

```nginx
server {
    listen 443 ssl;
    server_name rpc.yourdomain.com;
    
    ssl_certificate /path/to/cert.pem;
    ssl_certificate_key /path/to/key.pem;
    
    location / {
        proxy_pass http://localhost:8545;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        
        # Rate limiting
        limit_req zone=rpc_limit burst=10 nodelay;
    }
}
```

---

## 📊 Monitoring

### Health Check

```bash
# Check RPC server health
curl http://your-node-ip:8545/health
```

Response:
```json
{
  "status": "healthy",
  "upstream": "https://polygon-rpc.com",
  "current_block": 79559262,
  "connected": true
}
```

### Logs

RPC server logs are included in node logs:
```
✅ RPC Server connected to upstream: https://polygon-rpc.com
   Current block: 79559262
```

---

## 🎯 Deployment Strategy

### Option 1: All Nodes Run RPC (Recommended)

**Benefits:**
- Maximum decentralization
- Load distributed across all nodes
- High availability

**Configuration:**
```env
# Enable on all nodes
ENABLE_RPC_SERVER=true
```

### Option 2: Selected Nodes Run RPC

**Benefits:**
- Lower resource usage
- Only powerful nodes serve RPC

**Configuration:**
```env
# Enable only on selected nodes
ENABLE_RPC_SERVER=true  # Only on nodes with good resources
```

### Option 3: Dedicated RPC Node (Fly.io)

If you want a dedicated RPC node on Fly.io, see `RPC_FLY_DEPLOYMENT.md`

---

## 💰 Cost Comparison

### Separate RPC Server
- VPS: $30-70/month
- Bandwidth: $10-20/month
- **Total: ~$40-90/month**

### Node RPC (This Solution)
- **Cost: $0** (uses existing node infrastructure)
- No additional server needed
- Distributed across nodes

**Savings: $40-90/month!** 🎉

---

## ✅ Benefits Summary

1. **No Separate Server** - Uses existing nodes
2. **Distributed** - RPC across all nodes
3. **Resilient** - If one node down, others work
4. **Free** - No additional cost
5. **Scalable** - Add more nodes = more RPC capacity
6. **Decentralized** - True Web3 architecture

---

## 🚀 Next Steps

1. ✅ Enable RPC on your nodes
2. ✅ Update backend to use node RPCs
3. ✅ Update frontend to use node RPCs
4. ✅ Test and monitor
5. ✅ Enjoy decentralized RPC! 🎉

---

## 📝 Example: Full Node Setup

```env
# Node Configuration
NODE_NAME=node-1
COORDINATOR_URL=https://aiforge-backend.fly.dev

# RPC Server
ENABLE_RPC_SERVER=true
RPC_SERVER_PORT=8545
RPC_UPSTREAM_URL=https://polygon-rpc.com

# Platform Service
PLATFORM_PUBLIC_URL=http://your-node-ip:8001
```

**Result:**
- ✅ Node runs jobs
- ✅ Node serves platform API (port 8001)
- ✅ Node serves RPC (port 8545)
- ✅ All in one! 🎉

---

**Your network nodes are now RPC servers too!** 🌐

