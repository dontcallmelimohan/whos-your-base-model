"""跨模块数据契约。

字段与关系类型沿用 model-family-tree（MIT，Hesham Haroon）的 dist 口径：
    parents.json  : id, direct, total, d90, finetune, adapter, quantized, merge, family
    children_top  : parent -> [[child, downloads, total], ...]
    stats.json    : models / with_ancestry / edges / parents / roots / ghost_parents / cyclic_nodes / families

四个工作包都从这里取类型；改字段必须先改本文件并同步 docs/CONTRACTS.md。
"""

from __future__ import annotations

from enum import Enum
from typing import Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class RelationType(str, Enum):
    """Four lineage relation types and an unknown category."""

    FINETUNE = "finetune"
    ADAPTER = "adapter"
    QUANTIZED = "quantized"
    MERGE = "merge"
    UNKNOWN = "unknown"


class Direction(str, Enum):
    UPSTREAM = "upstream"
    DOWNSTREAM = "downstream"
    BOTH = "both"


class ItemList(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


# ---------------------------------------------------------------- 目录（A）


class SnapshotOut(BaseModel):
    id: str
    source: str
    snapshot_date: str
    input_hash: str | None = None
    rule_version: str
    scope_note: str | None = None


class ModelSummary(BaseModel):
    model_id: str
    author: str | None = None
    pipeline: str | None = None
    library: str | None = None
    downloads: int | None = None
    downloads_all: int | None = None
    likes: int | None = None
    created: str | None = None
    family: str | None = None
    ghost: bool = Field(default=False, description="A model ID without metadata in this snapshot.")


class DatasetLink(BaseModel):
    dataset_id: str
    source_field: str | None = None
    raw_value: str | None = None


class ModelDetail(ModelSummary):
    snapshot_id: str
    datasets: list[DatasetLink] = Field(default_factory=list)


class ImportRequest(BaseModel):
    source: str = Field(default="fixtures", description="fixtures | hubstats | modeltree")
    limit: int | None = Field(default=None, description="Maximum number of models to import.")
    snapshot_id: str | None = None


class ImportResult(BaseModel):
    snapshot_id: str
    source: str
    input_hash: str | None = None
    model_count: int
    relation_count: int
    dataset_link_count: int
    created_at: str


class ImportRecord(BaseModel):
    id: int
    snapshot_id: str
    source: str
    input_hash: str | None = None
    model_count: int
    relation_count: int
    dataset_link_count: int
    created_at: str


class SnapshotStats(BaseModel):
    """Snapshot coverage statistics."""

    snapshot_id: str
    model_count: int
    relation_count: int
    candidate_count: int = 0
    ghost_count: int
    family_count: int
    dataset_link_count: int
    type_distribution: list["TypeBucket"] = Field(default_factory=list)


class DatasetUsage(BaseModel):
    dataset_id: str
    model_count: int
    source_field: str | None = None


# ---------------------------------------------------------------- 图（B/C）


class GraphNode(BaseModel):
    """Node attributes compatible with the Cytoscape data object."""

    id: str
    label: str
    ghost: bool = False
    family: str | None = None
    downloads: int | None = None
    pipeline: str | None = None
    author: str | None = None


class GraphEdge(BaseModel):
    id: str
    source: str
    target: str
    type: RelationType = RelationType.UNKNOWN
    source_field: str | None = None


class GraphResponse(BaseModel):
    snapshot_id: str
    root: str
    view: str = "declared"
    direction: Direction
    depth: int
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    truncated: bool = False
    node_limit: int = 100
    node_count: int = 0
    edge_count: int = 0


# ---------------------------------------------------------------- 分析（D）


class Metrics(BaseModel):
    model_count: int
    edge_count: int = Field(description="Number of distinct typed edges.")
    unique_pair_count: int = Field(description="Number of distinct parent–child pairs.")
    parent_count: int = Field(description="Number of models with descendants.")
    root_count: int = Field(description="Number of models without a parent edge.")
    ghost_count: int = Field(description="Number of model IDs without metadata.")
    family_count: int
    cyclic_node_count: int = Field(description="Number of nodes in reciprocal pairs.")


class TypeBucket(BaseModel):
    type: RelationType
    count: int


class UpstreamRank(BaseModel):
    model_id: str
    direct: int = Field(description="Number of distinct direct descendants.")
    total: int = Field(description="Number of distinct reachable descendants, including indirect paths.")
    family: str | None = None


class FamilyBucket(BaseModel):
    family: str
    models: int
    total_descendants: int


class Concentration(BaseModel):
    """Parent concentration. See docs/CONTRACTS.md for the computation.

    hhi         = Sum of squared parent shares, on a scale from 0 to 1.
    hhi_scaled  = HHI multiplied by 10,000.
    top10_share = Combined share of the 10 leading parents.
    """

    hhi: float
    hhi_scaled: float
    top10_share: float
    parent_count: int


class DataQuality(BaseModel):
    ghost_ratio: float = Field(description="Share of parent models whose metadata is missing.")
    ghost_parent_count: int
    cyclic_node_count: int = Field(description="Number of nodes in reciprocal pairs.")


class CaseRef(BaseModel):
    title: str
    model_id: str
    note: str


class AnalysisResponse(BaseModel):
    snapshot_id: str
    rule_version: str
    scope_note: str | None = None
    metrics: Metrics
    concentration: Concentration
    data_quality: DataQuality
    type_distribution: list[TypeBucket]
    top_upstream: list[UpstreamRank]
    family_distribution: list[FamilyBucket]
    cases: list[CaseRef] = Field(default_factory=list)


# ---------------------------------------------------------------- 核验（模块三）


class EvidenceItem(BaseModel):
    id: str
    relation_id: str
    source_type: str
    source_path: str | None = None
    locator: str | None = None
    quote: str | None = None
    revision: str | None = None


class ReviewItem(BaseModel):
    id: int
    relation_id: str
    decision: str
    note: str | None = None
    reviewer: str | None = None
    created_at: str


class CandidateItem(BaseModel):
    relation_id: str
    parent_id: str
    child_id: str
    relation_type: RelationType
    origin: str
    status: str
    source_field: str | None = None
    evidence_count: int = 0


class RelationDetail(BaseModel):
    relation: CandidateItem
    evidence: list[EvidenceItem] = Field(default_factory=list)
    reviews: list[ReviewItem] = Field(default_factory=list)


class ReviewRequest(BaseModel):
    decision: str = Field(description="confirmed | rejected | unknown")
    note: str | None = None
    reviewer: str | None = None


class ExtractionRequest(BaseModel):
    snapshot_id: str | None = None
    source: str = "fixtures"


class ExtractionResult(BaseModel):
    snapshot_id: str
    source: str
    scanned_models: int
    created_candidates: int
    created_evidence: int
    skipped_declared: int


# ---------------------------------------------------------------- 对比（模块四）


class DiffEdge(BaseModel):
    relation_id: str
    parent_id: str
    child_id: str
    relation_type: RelationType
    status: str


class MetricDelta(BaseModel):
    """Compare a metric between the declared and augmented graphs. Shares are fractions."""

    declared: float
    completed: float
    delta: float


class DiffResponse(BaseModel):
    snapshot_id: str
    rule_version: str
    added_edges: list[DiffEdge] = Field(default_factory=list)
    pending_count: int = 0
    metrics: dict[str, MetricDelta] = Field(default_factory=dict)


# ---------------------------------------------------------------- 公共


class HealthResponse(BaseModel):
    status: str
    data_ready: bool
    snapshot_id: str | None = None
    model_count: int = 0
    relation_count: int = 0


class MetaResponse(BaseModel):
    max_page_size: int
    max_depth: int
    default_graph_nodes: int
    max_graph_nodes: int
    rule_version: str
    relation_types: list[str]


class ErrorBody(BaseModel):
    code: str
    message: str
    detail: object | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody
