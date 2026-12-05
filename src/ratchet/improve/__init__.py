"""The improvement loop: failure mining, clustering, proposers, validation and proposals."""

from ratchet.improve.cluster import Embedder, FailureCluster, HashingEmbedder, cluster_failures
from ratchet.improve.loop import ImproveConfig, ImproveResult, approve_proposal, reject_proposal, run_improvement, tool_effects
from ratchet.improve.mining import FailureRecord, mine_failures
from ratchet.improve.proposer import Candidate, LLMProposer, OfflineProposer, Proposer
from ratchet.improve.store import APPROVED, AUTO_REJECTED, PROPOSED, REJECTED, ProposalRecord, ProposalStore
from ratchet.improve.validate import AcceptanceConfig, SplitComparison, Validator, Verdict

__all__ = [
    "APPROVED",
    "AUTO_REJECTED",
    "PROPOSED",
    "REJECTED",
    "AcceptanceConfig",
    "Candidate",
    "Embedder",
    "FailureCluster",
    "FailureRecord",
    "HashingEmbedder",
    "ImproveConfig",
    "ImproveResult",
    "LLMProposer",
    "OfflineProposer",
    "ProposalRecord",
    "ProposalStore",
    "Proposer",
    "SplitComparison",
    "Validator",
    "Verdict",
    "approve_proposal",
    "cluster_failures",
    "mine_failures",
    "reject_proposal",
    "run_improvement",
    "tool_effects",
]
