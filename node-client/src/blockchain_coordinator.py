"""
Blockchain Coordinator Client
Connects nodes directly to smart contract instead of HTTP backend
"""
import logging
import time
from typing import Dict, Any, Optional
from web3 import Web3
from eth_account import Account
import json
import os

logger = logging.getLogger(__name__)

# NodeCoordinator Contract ABI
NODE_COORDINATOR_ABI = [
    {
        "inputs": [
            {"internalType": "string", "name": "nodeId", "type": "string"},
            {"internalType": "string", "name": "name", "type": "string"},
            {"internalType": "uint256", "name": "maxConcurrentJobs", "type": "uint256"},
            {"internalType": "bool", "name": "gpuEnabled", "type": "bool"},
            {"internalType": "bytes", "name": "encryptedResources", "type": "bytes"},
            {"internalType": "string", "name": "ipfsResourcesHash", "type": "string"}
        ],
        "name": "registerNode",
        "outputs": [],
        "stateMutability": "nonpayable",
        "type": "function"
    },
    {
        "inputs": [{"internalType": "string", "name": "nodeId", "type": "string"}],
        "name": "heartbeat",
        "outputs": [],
        "stateMutability": "nonpayable",
        "type": "function"
    },
    {
        "inputs": [{"internalType": "string", "name": "nodeId", "type": "string"}],
        "name": "pollJob",
        "outputs": [{"internalType": "uint256", "name": "", "type": "uint256"}],
        "stateMutability": "nonpayable",
        "type": "function"
    },
    {
        "inputs": [
            {"internalType": "uint256", "name": "jobId", "type": "uint256"},
            {"internalType": "uint8", "name": "status", "type": "uint8"},
            {"internalType": "bytes", "name": "encryptedResult", "type": "bytes"},
            {"internalType": "string", "name": "ipfsResultHash", "type": "string"}
        ],
        "name": "updateJobStatus",
        "outputs": [],
        "stateMutability": "nonpayable",
        "type": "function"
    },
    {
        "inputs": [{"internalType": "string", "name": "nodeId", "type": "string"}],
        "name": "getNode",
        "outputs": [
            {
                "components": [
                    {"internalType": "address", "name": "nodeOwner", "type": "address"},
                    {"internalType": "string", "name": "nodeId", "type": "string"},
                    {"internalType": "string", "name": "name", "type": "string"},
                    {"internalType": "bool", "name": "isActive", "type": "bool"},
                    {"internalType": "uint256", "name": "lastHeartbeat", "type": "uint256"},
                    {"internalType": "uint256", "name": "maxConcurrentJobs", "type": "uint256"},
                    {"internalType": "bool", "name": "gpuEnabled", "type": "bool"},
                    {"internalType": "uint256", "name": "totalJobsCompleted", "type": "uint256"},
                    {"internalType": "uint256", "name": "totalJobsFailed", "type": "uint256"},
                    {"internalType": "uint256", "name": "registeredAt", "type": "uint256"},
                    {"internalType": "bytes", "name": "encryptedResources", "type": "bytes"},
                    {"internalType": "string", "name": "ipfsResourcesHash", "type": "string"}
                ],
                "internalType": "struct NodeCoordinator.NodeInfo",
                "name": "",
                "type": "tuple"
            }
        ],
        "stateMutability": "view",
        "type": "function"
    },
    {
        "inputs": [{"internalType": "uint256", "name": "jobId", "type": "uint256"}],
        "name": "getJob",
        "outputs": [
            {
                "components": [
                    {"internalType": "uint256", "name": "jobId", "type": "uint256"},
                    {"internalType": "address", "name": "requester", "type": "address"},
                    {"internalType": "uint8", "name": "status", "type": "uint8"},
                    {"internalType": "uint8", "name": "category", "type": "uint8"},
                    {"internalType": "string", "name": "assignedNodeId", "type": "string"},
                    {"internalType": "uint256", "name": "createdAt", "type": "uint256"},
                    {"internalType": "uint256", "name": "assignedAt", "type": "uint256"},
                    {"internalType": "uint256", "name": "completedAt", "type": "uint256"},
                    {"internalType": "bytes", "name": "encryptedJobData", "type": "bytes"},
                    {"internalType": "string", "name": "ipfsJobDataHash", "type": "string"},
                    {"internalType": "bytes", "name": "encryptedResult", "type": "bytes"},
                    {"internalType": "string", "name": "ipfsResultHash", "type": "string"},
                    {"internalType": "uint256", "name": "rewardAmount", "type": "uint256"}
                ],
                "internalType": "struct NodeCoordinator.Job",
                "name": "",
                "type": "tuple"
            }
        ],
        "stateMutability": "view",
        "type": "function"
    }
]


class BlockchainCoordinator:
    """
    Blockchain-based coordinator client
    Connects nodes directly to smart contract instead of HTTP backend
    """
    
    def __init__(self, rpc_url: str, contract_address: str, private_key: str, chain_id: int = 137):
        """
        Initialize blockchain coordinator
        
        Args:
            rpc_url: Polygon RPC URL
            contract_address: NodeCoordinator contract address
            private_key: Node owner's private key
            chain_id: Chain ID (137 for Polygon mainnet, 80002 for Amoy testnet)
        """
        self.w3 = Web3(Web3.HTTPProvider(rpc_url))
        self.contract_address = Web3.to_checksum_address(contract_address)
        self.account = Account.from_key(private_key)
        self.chain_id = chain_id
        
        # Load contract
        self.contract = self.w3.eth.contract(
            address=self.contract_address,
            abi=NODE_COORDINATOR_ABI
        )
        
        # Verify connection
        if not self.w3.is_connected():
            raise ConnectionError("Failed to connect to blockchain")
        
        logger.info(f"Blockchain coordinator initialized")
        logger.info(f"Contract: {contract_address}")
        logger.info(f"Node owner: {self.account.address}")
    
    def register_node(
        self,
        node_id: str,
        name: str,
        max_concurrent_jobs: int,
        gpu_enabled: bool,
        encrypted_resources: bytes = b"",
        ipfs_resources_hash: str = ""
    ) -> Optional[str]:
        """
        Register node on smart contract
        
        Args:
            node_id: Unique node identifier
            name: Node name
            max_concurrent_jobs: Maximum concurrent jobs
            gpu_enabled: GPU availability
            encrypted_resources: Encrypted resource information
            ipfs_resources_hash: IPFS hash for large resource data
            
        Returns:
            Transaction hash if successful, None otherwise
        """
        try:
            nonce = self.w3.eth.get_transaction_count(self.account.address, 'pending')
            
            transaction = self.contract.functions.registerNode(
                node_id,
                name,
                max_concurrent_jobs,
                gpu_enabled,
                encrypted_resources,
                ipfs_resources_hash
            ).build_transaction({
                'from': self.account.address,
                'nonce': nonce,
                'gas': 500000,
                'gasPrice': self.w3.eth.gas_price,
                'chainId': self.chain_id
            })
            
            # Estimate gas
            try:
                estimated_gas = self.contract.functions.registerNode(
                    node_id, name, max_concurrent_jobs, gpu_enabled,
                    encrypted_resources, ipfs_resources_hash
                ).estimate_gas({'from': self.account.address})
                transaction['gas'] = int(estimated_gas * 1.2)
            except Exception as e:
                logger.warning(f"Gas estimation failed: {e}")
            
            # Sign and send
            signed_txn = self.account.sign_transaction(transaction)
            tx_hash = self.w3.eth.send_raw_transaction(signed_txn.rawTransaction)
            tx_hash_hex = tx_hash.hex()
            
            logger.info(f"Node registration transaction sent: {tx_hash_hex}")
            
            # Wait for confirmation
            receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash, timeout=120)
            if receipt.status == 1:
                logger.info(f"Node registered successfully: {node_id}")
                return tx_hash_hex
            else:
                logger.error(f"Node registration failed: transaction reverted")
                return None
                
        except Exception as e:
            logger.error(f"Failed to register node: {e}", exc_info=True)
            return None
    
    def heartbeat(self, node_id: str) -> bool:
        """
        Update node heartbeat on contract
        
        Args:
            node_id: Node identifier
            
        Returns:
            True if successful, False otherwise
        """
        try:
            nonce = self.w3.eth.get_transaction_count(self.account.address, 'pending')
            
            transaction = self.contract.functions.heartbeat(node_id).build_transaction({
                'from': self.account.address,
                'nonce': nonce,
                'gas': 100000,
                'gasPrice': self.w3.eth.gas_price,
                'chainId': self.chain_id
            })
            
            signed_txn = self.account.sign_transaction(transaction)
            tx_hash = self.w3.eth.send_raw_transaction(signed_txn.rawTransaction)
            
            # Wait for confirmation
            receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash, timeout=60)
            return receipt.status == 1
            
        except Exception as e:
            logger.error(f"Failed to send heartbeat: {e}", exc_info=True)
            return False
    
    def poll_job(self, node_id: str) -> Optional[Dict[str, Any]]:
        """
        Poll contract for available jobs
        
        Args:
            node_id: Node identifier
            
        Returns:
            Job dictionary if available, None otherwise
        """
        try:
            # Call pollJob function (this will assign job if available)
            nonce = self.w3.eth.get_transaction_count(self.account.address, 'pending')
            
            transaction = self.contract.functions.pollJob(node_id).build_transaction({
                'from': self.account.address,
                'nonce': nonce,
                'gas': 200000,
                'gasPrice': self.w3.eth.gas_price,
                'chainId': self.chain_id
            })
            
            signed_txn = self.account.sign_transaction(transaction)
            tx_hash = self.w3.eth.send_raw_transaction(signed_txn.rawTransaction)
            
            # Wait for confirmation
            receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash, timeout=60)
            
            if receipt.status == 1:
                # Get job ID from events
                job_id = None
                for log in receipt.logs:
                    try:
                        parsed = self.contract.events.JobAssigned().process_log(log)
                        job_id = parsed.args.jobId
                        break
                    except:
                        continue
                
                if job_id:
                    # Get full job details
                    job = self.get_job(job_id)
                    return job
            
            return None
            
        except Exception as e:
            logger.error(f"Failed to poll job: {e}", exc_info=True)
            return None
    
    def get_job(self, job_id: int) -> Optional[Dict[str, Any]]:
        """
        Get job details from contract
        
        Args:
            job_id: Job identifier
            
        Returns:
            Job dictionary if found, None otherwise
        """
        try:
            job = self.contract.functions.getJob(job_id).call()
            
            # Convert to dictionary
            job_dict = {
                'id': str(job[0]),  # jobId
                'requester': job[1],  # requester address
                'status': job[2],  # status (0=PENDING, 1=ASSIGNED, etc.)
                'category': job[3],  # category (0=PLATFORM, 1=FREE, 2=PAID)
                'assigned_node_id': job[4],  # assignedNodeId
                'created_at': job[5],  # createdAt timestamp
                'assigned_at': job[6],  # assignedAt timestamp
                'completed_at': job[7],  # completedAt timestamp
                'encrypted_job_data': job[8].hex() if job[8] else None,  # encryptedJobData
                'ipfs_job_data_hash': job[9],  # ipfsJobDataHash
                'encrypted_result': job[10].hex() if job[10] else None,  # encryptedResult
                'ipfs_result_hash': job[11],  # ipfsResultHash
                'reward_amount': job[12]  # rewardAmount
            }
            
            return job_dict
            
        except Exception as e:
            logger.error(f"Failed to get job: {e}", exc_info=True)
            return None
    
    def update_job_status(
        self,
        job_id: int,
        status: int,  # 0=PENDING, 1=ASSIGNED, 2=RUNNING, 3=COMPLETED, 4=FAILED, 5=CANCELLED
        encrypted_result: bytes = b"",
        ipfs_result_hash: str = ""
    ) -> Optional[str]:
        """
        Update job status on contract
        
        Args:
            job_id: Job identifier
            status: New status
            encrypted_result: Encrypted result data
            ipfs_result_hash: IPFS hash for large result data
            
        Returns:
            Transaction hash if successful, None otherwise
        """
        try:
            nonce = self.w3.eth.get_transaction_count(self.account.address, 'pending')
            
            transaction = self.contract.functions.updateJobStatus(
                job_id,
                status,
                encrypted_result,
                ipfs_result_hash
            ).build_transaction({
                'from': self.account.address,
                'nonce': nonce,
                'gas': 300000,
                'gasPrice': self.w3.eth.gas_price,
                'chainId': self.chain_id
            })
            
            signed_txn = self.account.sign_transaction(transaction)
            tx_hash = self.w3.eth.send_raw_transaction(signed_txn.rawTransaction)
            tx_hash_hex = tx_hash.hex()
            
            logger.info(f"Job status update transaction sent: {tx_hash_hex}")
            
            # Wait for confirmation
            receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash, timeout=120)
            if receipt.status == 1:
                logger.info(f"Job status updated successfully: {job_id}")
                return tx_hash_hex
            else:
                logger.error(f"Job status update failed: transaction reverted")
                return None
                
        except Exception as e:
            logger.error(f"Failed to update job status: {e}", exc_info=True)
            return None
    
    def get_node(self, node_id: str) -> Optional[Dict[str, Any]]:
        """
        Get node information from contract
        
        Args:
            node_id: Node identifier
            
        Returns:
            Node dictionary if found, None otherwise
        """
        try:
            node = self.contract.functions.getNode(node_id).call()
            
            # Convert to dictionary
            node_dict = {
                'node_owner': node[0],  # nodeOwner address
                'node_id': node[1],  # nodeId
                'name': node[2],  # name
                'is_active': node[3],  # isActive
                'last_heartbeat': node[4],  # lastHeartbeat timestamp
                'max_concurrent_jobs': node[5],  # maxConcurrentJobs
                'gpu_enabled': node[6],  # gpuEnabled
                'total_jobs_completed': node[7],  # totalJobsCompleted
                'total_jobs_failed': node[8],  # totalJobsFailed
                'registered_at': node[9],  # registeredAt timestamp
                'encrypted_resources': node[10].hex() if node[10] else None,  # encryptedResources
                'ipfs_resources_hash': node[11]  # ipfsResourcesHash
            }
            
            return node_dict
            
        except Exception as e:
            logger.error(f"Failed to get node: {e}", exc_info=True)
            return None


























