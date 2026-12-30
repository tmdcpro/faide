from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field


# --- Portfolio ---
class PortfolioCreate(BaseModel):
    name: str
    description: str = ""


class PortfolioUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None


class PortfolioResponse(BaseModel):
    id: int
    name: str
    description: str
    pinned_stats: list[str] = []
    pinned_stat_values: dict[str, float | None] = {}
    created_at: datetime
    updated_at: datetime
    account_count: int = 0
    total_pnl: float = 0.0
    total_balance: float = 0.0
    data_end: Optional[datetime] = None

    model_config = {"from_attributes": True}


# --- Account ---
class AccountCreate(BaseModel):
    name: str
    exchange: str
    initial_balance: float = 10000.0


class AccountUpdate(BaseModel):
    name: Optional[str] = None
    exchange: Optional[str] = None
    initial_balance: Optional[float] = None
    current_balance: Optional[float] = None
    is_pinned: Optional[bool] = None


class AccountResponse(BaseModel):
    id: int
    portfolio_id: int
    name: str
    exchange: str
    initial_balance: float
    current_balance: float
    is_pinned: bool = False
    pinned_stats: list[str] = []
    pinned_stat_values: dict[str, float | None] = {}
    created_at: datetime
    updated_at: datetime
    bot_count: int = 0
    total_pnl: float = 0.0
    total_trades: int = 0
    win_rate: float = 0.0

    model_config = {"from_attributes": True}


# --- Bot ---
class BotCreate(BaseModel):
    name: str
    strategy_type: str = "manual"
    symbol: str = "BTC/USDT"  # primary symbol (backward compat)
    symbols: list[str] = []  # additional symbols
    is_active: bool = True


class BotUpdate(BaseModel):
    name: Optional[str] = None
    strategy_type: Optional[str] = None
    symbol: Optional[str] = None
    symbols: Optional[list[str]] = None
    is_active: Optional[bool] = None
    is_pinned: Optional[bool] = None
    pinned_stats: Optional[list[str]] = None


class BotResponse(BaseModel):
    id: int
    account_id: int
    name: str
    strategy_type: str
    symbol: str
    symbols: list[str] = []
    is_active: bool
    is_pinned: bool = False
    pinned_stats: list[str] = []
    pinned_stat_values: dict[str, float | None] = {}
    created_at: datetime
    updated_at: datetime
    total_pnl: float = 0.0
    total_trades: int = 0
    win_count: int = 0
    loss_count: int = 0
    win_rate: float = 0.0
    sharpe_ratio: float = 0.0
    max_drawdown: float = 0.0
    profit_factor: float = 0.0

    model_config = {"from_attributes": True}


class SymbolPnlResponse(BaseModel):
    symbol: str
    total_pnl: float = 0.0
    total_trades: int = 0
    win_count: int = 0
    loss_count: int = 0
    win_rate: float = 0.0
    avg_pnl: float = 0.0


# --- Trade ---
class TradeCreate(BaseModel):
    symbol: str
    direction: str = "long"
    status: str = "closed"
    entry_price: float
    exit_price: Optional[float] = None
    quantity: float
    leverage: float = 1.0
    fee: float = 0.0
    entry_time: datetime
    exit_time: Optional[datetime] = None


class TradeUpdate(BaseModel):
    symbol: Optional[str] = None
    direction: Optional[str] = None
    status: Optional[str] = None
    entry_price: Optional[float] = None
    exit_price: Optional[float] = None
    quantity: Optional[float] = None
    leverage: Optional[float] = None
    fee: Optional[float] = None
    pnl: Optional[float] = None
    pnl_percent: Optional[float] = None
    entry_time: Optional[datetime] = None
    exit_time: Optional[datetime] = None
    is_pinned: Optional[bool] = None


class TradeResponse(BaseModel):
    id: int
    bot_id: int
    symbol: str
    direction: str
    status: str
    entry_price: float
    exit_price: Optional[float]
    quantity: float
    leverage: float
    pnl: float
    pnl_percent: float
    fee: float
    entry_time: datetime
    exit_time: Optional[datetime]
    is_pinned: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# --- PnL Record ---
class PnlRecordUpdate(BaseModel):
    pnl: Optional[float] = None
    trade_count: Optional[int] = None
    win_count: Optional[int] = None
    loss_count: Optional[int] = None
    is_pinned: Optional[bool] = None


class PnlRecordResponse(BaseModel):
    id: int
    bot_id: int
    date: datetime
    period_type: str
    pnl: float
    cumulative_pnl: float
    trade_count: int
    win_count: int
    loss_count: int
    is_pinned: bool

    model_config = {"from_attributes": True}


# --- Trade Generation ---
class TradeGenerateRequest(BaseModel):
    start_date: str  # ISO date string
    end_date: str  # ISO date string
    num_trades: int = 50
    win_rate_target: float = 55.0
    avg_pnl_percent: float = 2.0
    base_quantity: float = 0.1
    base_leverage: float = 5.0
    base_fee: float = 2.0
    base_price: float = 50000.0


class TradeGenerateResponse(BaseModel):
    generated: int
    bot_id: int
    start_date: str
    end_date: str


class RegenerateRequest(BaseModel):
    num_trades: Optional[int] = None
    start_date: Optional[str] = None  # ISO date string
    end_date: Optional[str] = None  # ISO date string


class RegenerateResponse(BaseModel):
    generated: int
    bot_id: int
    constraints_applied: dict[str, float] = {}
    bot_stats: dict = {}
    final_stats: dict = {}


# --- Date-range scoped regeneration ---
class RangeRegenerateRequest(BaseModel):
    start_date: str  # ISO date or datetime, inclusive
    end_date: str  # ISO date or datetime, inclusive (bare date = whole day)
    target_net_pnl: Optional[float] = None
    trades_per_day: Optional[float] = Field(default=None, gt=0, le=200)
    zero_activity_dates: list[str] = Field(default=[], max_length=3660)
    seed: Optional[int] = None
    regenerate_transactions: bool = False
    deposit_total: Optional[float] = Field(default=None, ge=0)
    withdrawal_total: Optional[float] = Field(default=None, ge=0)
    transaction_count: int = Field(default=2, ge=1, le=500)


class RangeRegenerateResponse(BaseModel):
    start_date: str
    end_date: str
    deleted_trades: int
    generated_trades: int
    deleted_transactions: int
    generated_transactions: int
    net_pnl: float
    bots_regenerated: int
    bots_skipped_locked: int
    preserved_rows: int
    zero_activity_days: list[str] = []


# --- Market Data ---
class MarketDataImport(BaseModel):
    exchange: str
    symbol: Optional[str] = None  # single symbol (backward compat)
    symbols: Optional[list[str]] = None  # multiple symbols
    timeframe: str = "1d"
    since: Optional[str] = None  # ISO date string
    end_date: Optional[str] = None  # ISO date string for end of range
    limit: int = 365


class OHLCVResponse(BaseModel):
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float


# --- Recalculation ---
class RecalculateRequest(BaseModel):
    entity_type: str  # "trade", "pnl_record", "bot", "account"
    entity_id: int
    field: str
    new_value: float
    pinned_fields: list[str] = []
    period_key: Optional[str] = None  # for per-period stat editing
    period_type: Optional[str] = None  # "daily", "weekly", "monthly"


class TogglePinRequest(BaseModel):
    entity_type: str  # "bot", "account", "trade", "period"
    entity_id: int
    field: Optional[str] = None  # for stat-level pin; None for entity-level
    period_key: Optional[str] = None  # for period-level pin
    period_type: Optional[str] = None
    pinned: bool = True


class TogglePinResponse(BaseModel):
    success: bool
    entity_type: str
    entity_id: int
    field: Optional[str] = None
    pinned: bool


class SetConstraintRequest(BaseModel):
    entity_type: str  # "bot", "account", "portfolio"
    entity_id: int
    field: str
    value: float


class SetConstraintResponse(BaseModel):
    success: bool
    entity_type: str
    entity_id: int
    field: str
    value: float


class RecalculateResponse(BaseModel):
    updated_trades: list[TradeResponse] = []
    updated_pnl_records: list[PnlRecordResponse] = []
    bot_stats: Optional[dict] = None
    account_stats: Optional[dict] = None
    portfolio_stats: Optional[dict] = None


# --- Period P&L ---
class PeriodPnlResponse(BaseModel):
    period: str  # e.g. "2024-01", "2024-W03", "2024-01-15"
    period_type: str  # "monthly", "weekly", "daily"
    pnl: float = 0.0
    cumulative_pnl: float = 0.0
    trade_count: int = 0
    win_count: int = 0
    loss_count: int = 0
    win_rate: float = 0.0
    drawdown: float = 0.0
    drawdown_percent: float = 0.0
    avg_pnl: float = 0.0
    best_trade: float = 0.0
    worst_trade: float = 0.0
    total_fees: float = 0.0
    profit_factor: float = 0.0
    is_pinned: bool = False

    model_config = {"from_attributes": True}


class PeriodPnlUpdate(BaseModel):
    pnl: Optional[float] = None
    trade_count: Optional[int] = None
    win_count: Optional[int] = None
    loss_count: Optional[int] = None
    win_rate: Optional[float] = None
    profit_factor: Optional[float] = None
    is_pinned: Optional[bool] = None


# --- Transactions ---
class TransactionCreate(BaseModel):
    type: str  # "deposit", "withdrawal", "transfer_in", or "transfer_out"
    amount: float
    note: str = ""
    date: str  # ISO date string


class TransactionUpdate(BaseModel):
    type: Optional[str] = None
    amount: Optional[float] = None
    note: Optional[str] = None
    date: Optional[str] = None


class TransactionResponse(BaseModel):
    id: int
    account_id: int
    type: str
    amount: float
    note: str
    date: datetime
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# --- Stats ---
class StatsResponse(BaseModel):
    total_pnl: float = 0.0
    gross_pnl: float = 0.0
    total_trades: int = 0
    win_count: int = 0
    loss_count: int = 0
    win_rate: float = 0.0
    avg_win: float = 0.0
    avg_loss: float = 0.0
    profit_factor: float = 0.0
    sharpe_ratio: float = 0.0
    sortino_ratio: float = 0.0
    max_drawdown: float = 0.0
    max_drawdown_percent: float = 0.0
    max_drawdown_date: Optional[str] = None
    max_drawdown_flows: float = 0.0
    max_drawdown_flows_percent: float = 0.0
    max_drawdown_flows_date: Optional[str] = None
    drawdown_baseline_missing: bool = False
    calmar_ratio: float = 0.0
    avg_trade_pnl: float = 0.0
    best_trade: float = 0.0
    worst_trade: float = 0.0
    best_trade_raw: float = 0.0
    worst_trade_raw: float = 0.0
    outlier_trade_count: int = 0
    best_day_pnl: float = 0.0
    best_day: Optional[str] = None
    worst_day_pnl: float = 0.0
    worst_day: Optional[str] = None
    best_week_pnl: float = 0.0
    best_week: Optional[str] = None
    worst_week_pnl: float = 0.0
    worst_week: Optional[str] = None
    total_fees: float = 0.0
    net_pnl: float = 0.0
    gross_pnl_with_flows: float = 0.0
    net_pnl_with_flows: float = 0.0
    total_deposits: float = 0.0
    total_withdrawals: float = 0.0
    total_transfers: float = 0.0
    net_flows: float = 0.0
    trading_balance: float = 0.0
    current_balance: float = 0.0
    roi_percent: float = 0.0
    roi_on_initial_percent: float = 0.0


# --- Equity Curve ---
class EquityCurvePoint(BaseModel):
    date: str
    balance: float
    cumulative_pnl: float
    drawdown: float
    drawdown_percent: float
    peak_balance: float
    daily_pnl: float
    trade_count: int
    win_count: int
    loss_count: int
    win_rate: float
    deposits: float = 0.0
    withdrawals: float = 0.0
    transfers: float = 0.0
    net_deposits_cumulative: float = 0.0
