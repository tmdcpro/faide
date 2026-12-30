import { useState, useEffect, useCallback } from 'react';
import {
  api,
  type Portfolio,
  type Account,
  type Bot,
  type Trade,
  type Stats,
  type PnlRecord,
  type DateRange,
} from '@/lib/api';
import { EditableStatsCard } from '@/components/EditableStatsCard';
import { TradeTable } from '@/components/TradeTable';
import { CreateDialog } from '@/components/CreateDialog';
import { CreateTradeDialog } from '@/components/CreateTradeDialog';
import { PnlChart } from '@/components/PnlChart';
import { PeriodPnlView } from '@/components/PeriodPnlView';
import { EditableField } from '@/components/EditableField';
import { MarketDataImportDialog } from '@/components/MarketDataImportDialog';
import { GenerateTradesDialog } from '@/components/GenerateTradesDialog';
import { CreateBotDialog } from '@/components/CreateBotDialog';
import { EditBotDialog } from '@/components/EditBotDialog';
import { SymbolPnlView } from '@/components/SymbolPnlView';
import { TransactionsView } from '@/components/TransactionsView';
import { EquityChart } from '@/components/EquityChart';
import { DateRangePicker, periodLabel } from '@/components/DateRangePicker';
import { RangeRegenerateDialog } from '@/components/RangeRegenerateDialog';
import { exportPortfolioReport } from '@/lib/exportReport';
import { describePortfolio } from '@/lib/describePortfolio';
import {
  ChevronRight,
  Plus,
  Trash2,
  ArrowLeft,
  BarChart3,
  Wallet,
  Bot as BotIcon,
  TrendingUp,
  RefreshCw,
  Download,
  Zap,
  Lock,
  Unlock,
  Pencil,
  Calendar,
} from 'lucide-react';

type View =
  | { type: 'portfolios' }
  | { type: 'portfolio'; portfolioId: number }
  | { type: 'account'; accountId: number; portfolioId: number }
  | { type: 'bot'; botId: number; accountId: number; portfolioId: number };

function App() {
  const [view, setView] = useState<View>({ type: 'portfolios' });
  const [portfolios, setPortfolios] = useState<Portfolio[]>([]);
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [bots, setBots] = useState<Bot[]>([]);
  const [trades, setTrades] = useState<Trade[]>([]);
  const [stats, setStats] = useState<Stats | null>(null);
  const [pnlRecords, setPnlRecords] = useState<PnlRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [showCreate, setShowCreate] = useState<string | null>(null);
  const [showMarketImport, setShowMarketImport] = useState(false);
  const [showGenerateTrades, setShowGenerateTrades] = useState(false);
  const [showRegenerate, setShowRegenerate] = useState<false | 'bot' | 'account' | 'portfolio'>(false);
  const [showRangeRegenerate, setShowRangeRegenerate] = useState<false | 'bot' | 'account' | 'portfolio'>(false);
  const [range, setRange] = useState<DateRange>({});
  const [refreshKey, setRefreshKey] = useState(0);
  const [showEdit, setShowEdit] = useState<null | 'portfolio' | 'account' | 'bot'>(null);
  const [regenerating, setRegenerating] = useState(false);
  const [currentPortfolio, setCurrentPortfolio] = useState<Portfolio | null>(null);
  const [currentAccount, setCurrentAccount] = useState<Account | null>(null);
  const [currentBot, setCurrentBot] = useState<Bot | null>(null);

  const [loadError, setLoadError] = useState<string | null>(null);

  const rangeInvalid = Boolean(
    range.start && range.end && new Date(range.start) > new Date(range.end)
  );

  // Load data based on current view
  const loadData = useCallback(async () => {
    if (rangeInvalid) {
      setStats(null);
      setTrades([]);
      setPnlRecords([]);
      return;
    }
    setLoading(true);
    setLoadError(null);
    try {
      if (view.type === 'portfolios') {
        const data = await api.listPortfolios();
        setPortfolios(data);
      } else if (view.type === 'portfolio') {
        const [portfolio, accts] = await Promise.all([
          api.getPortfolio(view.portfolioId),
          api.listAccounts(view.portfolioId, range),
        ]);
        setCurrentPortfolio(portfolio);
        setAccounts(accts);
        if (accts.length > 0) {
          const s = await api.getPortfolioStats(view.portfolioId, range);
          setStats(s);
        } else {
          setStats(null);
        }
      } else if (view.type === 'account') {
        const [account, botList, s] = await Promise.all([
          api.getAccount(view.accountId),
          api.listBots(view.accountId, range),
          api.getAccountStats(view.accountId, range),
        ]);
        setCurrentAccount(account);
        setBots(botList);
        setStats(s);
      } else if (view.type === 'bot') {
        const [bot, tradeList, s, pnl] = await Promise.all([
          api.getBot(view.botId),
          api.listTrades(view.botId, range),
          api.getBotStats(view.botId, range),
          api.getPnlRecords(view.botId, undefined, range),
        ]);
        setCurrentBot(bot);
        setTrades(tradeList);
        setStats(s);
        setPnlRecords(pnl);
      }
    } catch (e) {
      console.error('Load failed:', e);
      // Never leave the previous view's numbers on screen under the new title.
      setStats(null);
      setTrades([]);
      setPnlRecords([]);
      setLoadError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, [view, range, rangeInvalid]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleBack = () => {
    if (view.type === 'bot') {
      setView({ type: 'account', accountId: view.accountId, portfolioId: view.portfolioId });
    } else if (view.type === 'account') {
      setView({ type: 'portfolio', portfolioId: view.portfolioId });
    } else if (view.type === 'portfolio') {
      setView({ type: 'portfolios' });
    }
  };

  // Breadcrumb
  const renderBreadcrumb = () => {
    const crumbs: { label: string; onClick?: () => void }[] = [
      { label: 'Portfolios', onClick: () => setView({ type: 'portfolios' }) },
    ];

    if (view.type !== 'portfolios') {
      crumbs.push({
        label: currentPortfolio?.name || 'Portfolio',
        onClick: () => setView({ type: 'portfolio', portfolioId: view.portfolioId }),
      });
    }
    if (view.type === 'account' || view.type === 'bot') {
      crumbs.push({
        label: currentAccount?.name || 'Account',
        onClick: view.type === 'bot'
          ? () => setView({ type: 'account', accountId: view.accountId, portfolioId: view.portfolioId })
          : undefined,
      });
    }
    if (view.type === 'bot') {
      crumbs.push({ label: currentBot?.name || 'Bot' });
    }

    return (
      <div className="flex items-center gap-1 text-sm text-gray-400 mb-4">
        {crumbs.map((crumb, i) => (
          <span key={i} className="flex items-center gap-1">
            {i > 0 && <ChevronRight size={14} />}
            {crumb.onClick ? (
              <button onClick={crumb.onClick} className="hover:text-white transition-colors">
                {crumb.label}
              </button>
            ) : (
              <span className="text-white">{crumb.label}</span>
            )}
          </span>
        ))}
      </div>
    );
  };

  // Portfolios List View
  const renderPortfolios = () => (
    <div>
      <div className="flex items-center justify-between mb-6">
        <h1 className="text-2xl font-bold">Portfolios</h1>
        <button
          onClick={() => setShowCreate('portfolio')}
          className="flex items-center gap-2 px-4 py-2 bg-blue-600 hover:bg-blue-500 rounded-lg text-sm font-medium transition-colors"
        >
          <Plus size={16} /> New Portfolio
        </button>
      </div>

      {portfolios.length === 0 ? (
        <div className="text-center py-16 text-gray-500">
          <Wallet size={48} className="mx-auto mb-4 opacity-50" />
          <p className="text-lg mb-2">No portfolios yet</p>
          <p className="text-sm">Create your first simulated portfolio to get started.</p>
        </div>
      ) : (
        <div className="grid gap-4">
          {portfolios.map((p) => (
            <div
              key={p.id}
              onClick={() => setView({ type: 'portfolio', portfolioId: p.id })}
              className="bg-slate-800 border border-slate-700 rounded-lg p-4 cursor-pointer hover:border-blue-500/50 transition-colors"
            >
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="font-semibold text-lg">{p.name}</h3>
                  <p className="text-sm text-gray-400">{describePortfolio(p) || 'No description'}</p>
                </div>
                <div className="text-right">
                  <div className={`text-lg font-mono font-bold ${p.total_pnl >= 0 ? 'text-green-400' : 'text-red-400'}`}>
                    ${p.total_pnl.toLocaleString(undefined, { minimumFractionDigits: 2 })}
                  </div>
                  <div className="text-xs text-gray-400">
                    {p.account_count} account{p.account_count !== 1 ? 's' : ''} | Balance: ${p.total_balance.toLocaleString(undefined, { minimumFractionDigits: 2 })}
                  </div>
                </div>
                <ChevronRight size={20} className="text-gray-500 ml-4" />
              </div>
            </div>
          ))}
        </div>
      )}

      {showCreate === 'portfolio' && (
        <CreateDialog
          title="Create Portfolio"
          fields={[
            { name: 'name', label: 'Portfolio Name', type: 'text', required: true, defaultValue: '' },
            { name: 'description', label: 'Description', type: 'text', defaultValue: '' },
          ]}
          onSubmit={async (data) => {
            await api.createPortfolio({ name: data.name as string, description: data.description as string });
            loadData();
          }}
          onClose={() => setShowCreate(null)}
        />
      )}
    </div>
  );

  // Portfolio Detail View
  const renderPortfolioDetail = () => {
    if (view.type !== 'portfolio') return null;
    return (
    <div>
      <div className="flex items-center justify-between mb-6">
        <div className="flex items-center gap-3">
          <button onClick={handleBack} className="p-2 hover:bg-slate-700 rounded-lg transition-colors">
            <ArrowLeft size={20} />
          </button>
          <div>
            <h1 className="text-2xl font-bold">{currentPortfolio?.name}</h1>
            <p className="text-sm text-gray-400">{currentPortfolio && describePortfolio(currentPortfolio)}</p>
          </div>
          <button
            onClick={() => setShowEdit('portfolio')}
            className="p-2 hover:bg-slate-700 rounded-lg transition-colors text-gray-400 hover:text-white"
            title="Edit portfolio"
          >
            <Pencil size={16} />
          </button>
        </div>
        <div className="flex items-center gap-2">
          <button onClick={loadData} className="p-2 hover:bg-slate-700 rounded-lg transition-colors" title="Refresh">
            <RefreshCw size={16} />
          </button>
          <button
            onClick={async () => {
              try {
                await exportPortfolioReport(view.portfolioId);
              } catch (e) {
                alert('Export failed: ' + (e instanceof Error ? e.message : 'Unknown error'));
              }
            }}
            className="flex items-center gap-2 px-4 py-2 bg-emerald-600 hover:bg-emerald-500 rounded-lg text-sm font-medium transition-colors"
            title="Export read-only HTML report"
          >
            <Download size={16} /> Export Report
          </button>
          <button
            onClick={() => setShowRangeRegenerate('portfolio')}
            className="flex items-center gap-2 px-4 py-2 bg-indigo-600 hover:bg-indigo-500 rounded-lg text-sm font-medium transition-colors"
            title="Generate or regenerate data only inside the selected period"
          >
            <Calendar size={16} /> Period Data
          </button>
          <button
            onClick={() => setShowRegenerate('portfolio')}
            className="flex items-center gap-2 px-4 py-2 bg-purple-600 hover:bg-purple-500 rounded-lg text-sm font-medium transition-colors"
            title="Regenerate all bot trades across all accounts while respecting locked values"
          >
            <RefreshCw size={16} /> Regenerate
          </button>
          <button
            onClick={() => setShowCreate('account')}
            className="flex items-center gap-2 px-4 py-2 bg-blue-600 hover:bg-blue-500 rounded-lg text-sm font-medium transition-colors"
          >
            <Plus size={16} /> Add Account
          </button>
          <button
            onClick={async () => {
              if (currentPortfolio && confirm('Delete this portfolio?')) {
                await api.deletePortfolio(currentPortfolio.id);
                setView({ type: 'portfolios' });
              }
            }}
            className="p-2 hover:bg-slate-700 rounded-lg text-gray-400 hover:text-red-400 transition-colors"
          >
            <Trash2 size={16} />
          </button>
        </div>
      </div>

      {stats && stats.total_trades > 0 && (
        <>
          <EditableStatsCard
            stats={stats}
            title="Portfolio Statistics"
            entityType="portfolio"
            entityId={view.portfolioId}
            pinnedStats={currentPortfolio?.pinned_stats || []}
            pinnedStatValues={currentPortfolio?.pinned_stat_values || {}}
            onRecalculated={loadData}
          />
          <div className="mt-4">
            <EquityChart
              key={refreshKey}
              entityType="portfolio"
              entityId={view.portfolioId}
              range={range}
              initialBalance={accounts.reduce((s, a) => s + (a.initial_balance || 0), 0)}
            />
          </div>
          <div className="mt-4">
            <PeriodPnlView key={refreshKey} entityType="portfolio" entityId={view.portfolioId} range={range} onRecalculated={loadData} />
          </div>
        </>
      )}

      {view.type === 'portfolio' && (
        <div className="mt-4">
          <TransactionsView key={refreshKey} portfolioId={view.portfolioId} range={range} />
        </div>
      )}

      <div className="mt-6">
        <h2 className="text-lg font-semibold mb-4">Accounts</h2>
        {accounts.length === 0 ? (
          <div className="text-center py-12 text-gray-500">
            <Wallet size={40} className="mx-auto mb-3 opacity-50" />
            <p>No accounts yet. Add an exchange account to get started.</p>
          </div>
        ) : (
          <div className="grid gap-3">
            {accounts.map((a) => (
              <div
                key={a.id}
                onClick={() => setView({ type: 'account', accountId: a.id, portfolioId: view.portfolioId })}
                className="bg-slate-800 border border-slate-700 rounded-lg p-4 cursor-pointer hover:border-blue-500/50 transition-colors"
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-3">
                    <div className="w-10 h-10 rounded-lg bg-slate-700 flex items-center justify-center">
                      <Wallet size={20} className="text-blue-400" />
                    </div>
                    <div>
                      <h3 className="font-medium">
                        {a.name}
                        {a.is_pinned && <Lock size={12} className="inline ml-1 text-yellow-400" />}
                      </h3>
                      <p className="text-xs text-gray-400">
                        {a.exchange.replace('_', ' ').toUpperCase()} | {a.bot_count} bot{a.bot_count !== 1 ? 's' : ''} | {a.total_trades} trades
                      </p>
                    </div>
                  </div>
                  <div className="text-right flex items-center gap-4">
                    <div>
                      <div className="text-xs text-gray-400">Balance</div>
                      <div className="font-mono text-sm">
                        <EditableField
                          value={a.current_balance}
                          onSave={async (v) => {
                            await api.updateAccount(a.id, { current_balance: v as number });
                            loadData();
                          }}
                          prefix="$"
                        />
                      </div>
                    </div>
                    <div>
                      <div className="text-xs text-gray-400">P&L</div>
                      <div className={`font-mono text-sm font-medium ${a.total_pnl >= 0 ? 'text-green-400' : 'text-red-400'}`}>
                        ${a.total_pnl.toFixed(2)}
                      </div>
                    </div>
                    <div>
                      <div className="text-xs text-gray-400">Win Rate</div>
                      <div className="font-mono text-sm">{a.win_rate.toFixed(1)}%</div>
                    </div>
                    <ChevronRight size={20} className="text-gray-500" />
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {showCreate === 'account' && (
        <CreateDialog
          title="Add Exchange Account"
          fields={[
            { name: 'name', label: 'Account Name', type: 'text', required: true, defaultValue: '' },
            {
              name: 'exchange', label: 'Exchange', type: 'select',
              options: [
                { value: 'bitget_futures', label: 'Bitget Futures' },
                { value: 'phemex_futures', label: 'Phemex Futures' },
                { value: 'kraken', label: 'Kraken' },
              ],
              defaultValue: 'bitget_futures',
            },
            { name: 'initial_balance', label: 'Initial Balance ($)', type: 'number', defaultValue: 10000 },
          ]}
          onSubmit={async (data) => {
            await api.createAccount(view.portfolioId, {
              name: data.name as string,
              exchange: data.exchange as string,
              initial_balance: data.initial_balance as number,
            });
            loadData();
          }}
          onClose={() => setShowCreate(null)}
        />
      )}

      {showEdit === 'portfolio' && currentPortfolio && (
        <CreateDialog
          title="Edit Portfolio"
          submitLabel="Save"
          fields={[
            { name: 'name', label: 'Portfolio Name', type: 'text', required: true, defaultValue: currentPortfolio.name },
            { name: 'description', label: 'Description', type: 'text', defaultValue: currentPortfolio.description },
          ]}
          onSubmit={async (data) => {
            await api.updatePortfolio(currentPortfolio.id, {
              name: data.name as string,
              description: data.description as string,
            });
            loadData();
          }}
          onClose={() => setShowEdit(null)}
        />
      )}

      {showRegenerate === 'portfolio' && currentPortfolio && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
          <div className="bg-slate-800 rounded-lg border border-slate-700 p-6 w-full max-w-md">
            <h2 className="text-lg font-bold mb-4">Regenerate Portfolio Stats</h2>
            <p className="text-sm text-gray-400 mb-4">
              This will regenerate trades for all unfrozen bots across all unfrozen accounts.
              {(currentPortfolio.pinned_stats?.length ?? 0) > 0 ? (
                <span> Portfolio-level locked values will be distributed as constraints across accounts and bots.</span>
              ) : (
                <span> No portfolio-level stats are locked. Account and bot-level locks will still be respected.</span>
              )}
            </p>

            {(currentPortfolio.pinned_stats?.length ?? 0) > 0 && stats && (
              <div className="bg-slate-700/50 rounded-lg p-3 mb-4">
                <p className="text-xs text-yellow-400 font-medium mb-2 flex items-center gap-1">
                  <Lock size={12} /> Portfolio constraints:
                </p>
                <div className="space-y-1">
                  {currentPortfolio.pinned_stats.map((field: string) => {
                    const computedValue = (stats as unknown as Record<string, number>)[field];
                    const constraintVal = currentPortfolio.pinned_stat_values?.[field];
                    const displayValue = constraintVal ?? computedValue;
                    const label = field.replace(/_/g, ' ').replace(/\b\w/g, (c: string) => c.toUpperCase());
                    return (
                      <div key={field} className="flex justify-between text-sm">
                        <span className="text-gray-300">{label}</span>
                        <span className="text-yellow-400 font-mono">
                          {typeof displayValue === 'number' ? displayValue.toLocaleString(undefined, { maximumFractionDigits: 4 }) : 'N/A'}
                        </span>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {accounts.some(a => (a.pinned_stats?.length ?? 0) > 0) && (
              <div className="bg-slate-700/50 rounded-lg p-3 mb-4">
                <p className="text-xs text-blue-400 font-medium mb-2 flex items-center gap-1">
                  <Lock size={12} /> Account-level constraints:
                </p>
                <div className="space-y-1">
                  {accounts.filter(a => (a.pinned_stats?.length ?? 0) > 0).map(a => (
                    <div key={a.id} className="text-sm text-gray-300">
                      <span className="font-medium">{a.name}:</span>{' '}
                      {a.pinned_stats.map((f: string) => f.replace(/_/g, ' ')).join(', ')}
                    </div>
                  ))}
                </div>
              </div>
            )}

            {accounts.some(a => a.is_pinned) && (
              <div className="bg-slate-700/50 rounded-lg p-3 mb-4">
                <p className="text-xs text-gray-400 font-medium mb-2">
                  Frozen accounts (will be skipped): {accounts.filter(a => a.is_pinned).map(a => a.name).join(', ')}
                </p>
              </div>
            )}

            <div className="flex justify-end gap-3">
              <button
                onClick={() => setShowRegenerate(false)}
                className="px-4 py-2 bg-slate-700 hover:bg-slate-600 rounded-lg text-sm transition-colors"
                disabled={regenerating}
              >
                Cancel
              </button>
              <button
                onClick={async () => {
                  setRegenerating(true);
                  try {
                    await api.regeneratePortfolio(currentPortfolio.id);
                    loadData();
                  } catch (e) {
                    console.error('Portfolio regeneration failed:', e);
                    alert(`Regeneration failed: ${e instanceof Error ? e.message : 'Unknown error'}`);
                  } finally {
                    setRegenerating(false);
                    setShowRegenerate(false);
                  }
                }}
                disabled={regenerating}
                className="flex items-center gap-2 px-4 py-2 bg-purple-600 hover:bg-purple-500 disabled:bg-purple-800 disabled:text-gray-400 rounded-lg text-sm font-medium transition-colors"
              >
                {regenerating ? (
                  <>
                    <RefreshCw size={14} className="animate-spin" /> Regenerating...
                  </>
                ) : (
                  <>
                    <RefreshCw size={14} /> Regenerate
                  </>
                )}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
    );
  };

  // Account Detail View
  const renderAccountDetail = () => {
    if (view.type !== 'account') return null;
    return (
      <div>
        <div className="flex items-center justify-between mb-6">
          <div className="flex items-center gap-3">
            <button onClick={handleBack} className="p-2 hover:bg-slate-700 rounded-lg transition-colors">
              <ArrowLeft size={20} />
            </button>
            <div>
              <h1 className="text-2xl font-bold">{currentAccount?.name}</h1>
              <p className="text-xs text-gray-400">
                {currentAccount?.exchange.replace('_', ' ').toUpperCase()} | Initial: $
                {currentAccount?.initial_balance.toLocaleString()}
                {currentAccount?.is_pinned && (
                  <span className="text-yellow-400 ml-1">
                    <Lock size={12} className="inline" /> Frozen
                  </span>
                )}
              </p>
            </div>
            <button
              onClick={() => setShowEdit('account')}
              className="p-2 hover:bg-slate-700 rounded-lg transition-colors text-gray-400 hover:text-white"
              title="Edit account"
            >
              <Pencil size={16} />
            </button>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={async () => {
                if (!currentAccount) return;
                await api.togglePin({
                  entity_type: 'account',
                  entity_id: currentAccount.id,
                  pinned: !currentAccount.is_pinned,
                });
                loadData();
              }}
              className={`flex items-center gap-1 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
                currentAccount?.is_pinned
                  ? 'bg-yellow-600/20 text-yellow-400 hover:bg-yellow-600/30'
                  : 'bg-slate-700 text-gray-400 hover:bg-slate-600'
              }`}
              title={currentAccount?.is_pinned ? 'Unfreeze account — portfolio edits will affect this account' : 'Freeze account — protect from portfolio recalculation'}
            >
              {currentAccount?.is_pinned ? <Lock size={14} /> : <Unlock size={14} />}
              {currentAccount?.is_pinned ? 'Frozen' : 'Freeze'}
            </button>
            <button onClick={loadData} className="p-2 hover:bg-slate-700 rounded-lg transition-colors">
              <RefreshCw size={16} />
            </button>
            <button
              onClick={() => setShowRangeRegenerate('account')}
              className="flex items-center gap-2 px-4 py-2 bg-indigo-600 hover:bg-indigo-500 rounded-lg text-sm font-medium transition-colors"
              title="Generate or regenerate data only inside the selected period"
            >
              <Calendar size={16} /> Period Data
            </button>
            <button
              onClick={() => setShowRegenerate('account')}
              className="flex items-center gap-2 px-4 py-2 bg-purple-600 hover:bg-purple-500 rounded-lg text-sm font-medium transition-colors"
              title="Regenerate all bot trades in this account while respecting locked values"
            >
              <RefreshCw size={16} /> Regenerate
            </button>
            <button
              onClick={() => setShowCreate('bot')}
              className="flex items-center gap-2 px-4 py-2 bg-blue-600 hover:bg-blue-500 rounded-lg text-sm font-medium transition-colors"
            >
              <Plus size={16} /> Add Bot
            </button>
            <button
              onClick={async () => {
                if (currentAccount && confirm('Delete this account?')) {
                  await api.deleteAccount(currentAccount.id);
                  handleBack();
                }
              }}
              className="p-2 hover:bg-slate-700 rounded-lg text-gray-400 hover:text-red-400 transition-colors"
            >
              <Trash2 size={16} />
            </button>
          </div>
        </div>

        {stats && stats.total_trades > 0 && (
          <>
            <EditableStatsCard
              stats={stats}
              title="Account Statistics"
              entityType="account"
              entityId={view.accountId}
              pinnedStats={currentAccount?.pinned_stats || []}
              pinnedStatValues={currentAccount?.pinned_stat_values || {}}
              onRecalculated={loadData}
            />
            <div className="mt-4">
              <EquityChart
                key={refreshKey}
                entityType="account"
                entityId={view.accountId}
                range={range}
                initialBalance={currentAccount?.initial_balance}
              />
            </div>
            <div className="mt-4">
              <PeriodPnlView key={refreshKey} entityType="account" entityId={view.accountId} range={range} onRecalculated={loadData} />
            </div>
          </>
        )}

        <div className="mt-4">
          <TransactionsView key={refreshKey} accountId={view.accountId} range={range} onChanged={loadData} />
        </div>

        <div className="mt-6">
          <h2 className="text-lg font-semibold mb-4">Bots / Strategies</h2>
          {bots.length === 0 ? (
            <div className="text-center py-12 text-gray-500">
              <BotIcon size={40} className="mx-auto mb-3 opacity-50" />
              <p>No bots yet. Create a bot or strategy to start tracking trades.</p>
            </div>
          ) : (
            <div className="grid gap-3">
              {bots.map((b) => (
                <div
                  key={b.id}
                  onClick={() =>
                    setView({
                      type: 'bot',
                      botId: b.id,
                      accountId: view.accountId,
                      portfolioId: view.portfolioId,
                    })
                  }
                  className="bg-slate-800 border border-slate-700 rounded-lg p-4 cursor-pointer hover:border-blue-500/50 transition-colors"
                >
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-3">
                      <div className="w-10 h-10 rounded-lg bg-slate-700 flex items-center justify-center">
                        <BotIcon size={20} className={b.is_active ? 'text-green-400' : 'text-gray-400'} />
                      </div>
                      <div>
                        <h3 className="font-medium">
                          {b.name}
                          {b.is_pinned && <Lock size={12} className="inline ml-1 text-yellow-400" />}
                        </h3>
                        <p className="text-xs text-gray-400">
                          {b.strategy_type} | {b.symbols && b.symbols.length > 1 ? `${b.symbols.length} symbols` : b.symbol} | {b.total_trades} trades
                        </p>
                      </div>
                    </div>
                    <div className="text-right flex items-center gap-4">
                      <div>
                        <div className="text-xs text-gray-400">P&L</div>
                        <div className={`font-mono text-sm font-medium ${b.total_pnl >= 0 ? 'text-green-400' : 'text-red-400'}`}>
                          ${b.total_pnl.toFixed(2)}
                        </div>
                      </div>
                      <div>
                        <div className="text-xs text-gray-400">Win Rate</div>
                        <div className="font-mono text-sm">{b.win_rate.toFixed(1)}%</div>
                      </div>
                      <div>
                        <div className="text-xs text-gray-400">Sharpe</div>
                        <div className="font-mono text-sm">{b.sharpe_ratio.toFixed(2)}</div>
                      </div>
                      <div>
                        <div className="text-xs text-gray-400">PF</div>
                        <div className="font-mono text-sm">{b.profit_factor.toFixed(2)}</div>
                      </div>
                      <ChevronRight size={20} className="text-gray-500" />
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {showCreate === 'bot' && (
          <CreateBotDialog
            accountExchange={currentAccount?.exchange || 'bitget_futures'}
            onSubmit={async (data) => {
              await api.createBot(view.accountId, {
                name: data.name,
                strategy_type: data.strategy_type,
                symbol: data.symbol,
                symbols: data.symbols,
              });
              loadData();
            }}
            onClose={() => setShowCreate(null)}
          />
        )}

        {showEdit === 'account' && currentAccount && (
          <CreateDialog
            title="Edit Account"
            submitLabel="Save"
            fields={[
              { name: 'name', label: 'Account Name', type: 'text', required: true, defaultValue: currentAccount.name },
              {
                name: 'exchange', label: 'Exchange', type: 'select',
                options: [
                  { value: 'bitget_futures', label: 'Bitget Futures' },
                  { value: 'phemex_futures', label: 'Phemex Futures' },
                  { value: 'kraken', label: 'Kraken' },
                ],
                defaultValue: currentAccount.exchange,
              },
              { name: 'initial_balance', label: 'Initial Balance ($)', type: 'number', defaultValue: currentAccount.initial_balance },
            ]}
            onSubmit={async (data) => {
              await api.updateAccount(currentAccount.id, {
                name: data.name as string,
                exchange: data.exchange as string,
                initial_balance: data.initial_balance as number,
              });
              loadData();
            }}
            onClose={() => setShowEdit(null)}
          />
        )}

        {showRegenerate === 'account' && currentAccount && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
            <div className="bg-slate-800 rounded-lg border border-slate-700 p-6 w-full max-w-md">
              <h2 className="text-lg font-bold mb-4">Regenerate Account Stats</h2>
              <p className="text-sm text-gray-400 mb-4">
                This will regenerate trades for all unfrozen bots in this account.
                {(currentAccount.pinned_stats?.length ?? 0) > 0 ? (
                  <span> Account-level locked values will be respected as constraints.</span>
                ) : (
                  <span> No account-level stats are locked. Bot-level locks will still be respected.</span>
                )}
              </p>

              {(currentAccount.pinned_stats?.length ?? 0) > 0 && stats && (
                <div className="bg-slate-700/50 rounded-lg p-3 mb-4">
                  <p className="text-xs text-yellow-400 font-medium mb-2 flex items-center gap-1">
                    <Lock size={12} /> Account constraints:
                  </p>
                  <div className="space-y-1">
                    {currentAccount.pinned_stats.map((field: string) => {
                      const computedValue = (stats as unknown as Record<string, number>)[field];
                      const constraintVal = currentAccount.pinned_stat_values?.[field];
                      const displayValue = constraintVal ?? computedValue;
                      const label = field.replace(/_/g, ' ').replace(/\b\w/g, (c: string) => c.toUpperCase());
                      return (
                        <div key={field} className="flex justify-between text-sm">
                          <span className="text-gray-300">{label}</span>
                          <span className="text-yellow-400 font-mono">
                            {typeof displayValue === 'number' ? displayValue.toLocaleString(undefined, { maximumFractionDigits: 4 }) : 'N/A'}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              {bots.some(b => (b.pinned_stats?.length ?? 0) > 0) && (
                <div className="bg-slate-700/50 rounded-lg p-3 mb-4">
                  <p className="text-xs text-blue-400 font-medium mb-2 flex items-center gap-1">
                    <Lock size={12} /> Bot-level constraints:
                  </p>
                  <div className="space-y-1">
                    {bots.filter(b => (b.pinned_stats?.length ?? 0) > 0).map(b => (
                      <div key={b.id} className="text-sm text-gray-300">
                        <span className="font-medium">{b.name}:</span>{' '}
                        {b.pinned_stats.map(f => f.replace(/_/g, ' ')).join(', ')}
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {bots.some(b => b.is_pinned) && (
                <div className="bg-slate-700/50 rounded-lg p-3 mb-4">
                  <p className="text-xs text-gray-400 font-medium mb-2">
                    Frozen bots (will be skipped): {bots.filter(b => b.is_pinned).map(b => b.name).join(', ')}
                  </p>
                </div>
              )}

              <div className="flex justify-end gap-3">
                <button
                  onClick={() => setShowRegenerate(false)}
                  className="px-4 py-2 bg-slate-700 hover:bg-slate-600 rounded-lg text-sm transition-colors"
                  disabled={regenerating}
                >
                  Cancel
                </button>
                <button
                  onClick={async () => {
                    setRegenerating(true);
                    try {
                      await api.regenerateAccount(currentAccount.id);
                      loadData();
                    } catch (e) {
                      console.error('Account regeneration failed:', e);
                      alert(`Regeneration failed: ${e instanceof Error ? e.message : 'Unknown error'}`);
                    } finally {
                      setRegenerating(false);
                      setShowRegenerate(false);
                    }
                  }}
                  disabled={regenerating}
                  className="flex items-center gap-2 px-4 py-2 bg-purple-600 hover:bg-purple-500 disabled:bg-purple-800 disabled:text-gray-400 rounded-lg text-sm font-medium transition-colors"
                >
                  {regenerating ? (
                    <>
                      <RefreshCw size={14} className="animate-spin" /> Regenerating...
                    </>
                  ) : (
                    <>
                      <RefreshCw size={14} /> Regenerate
                    </>
                  )}
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    );
  };

  // Bot Detail View
  const renderBotDetail = () => {
    if (view.type !== 'bot') return null;
    return (
      <div>
        <div className="flex items-center justify-between mb-6">
          <div className="flex items-center gap-3">
            <button onClick={handleBack} className="p-2 hover:bg-slate-700 rounded-lg transition-colors">
              <ArrowLeft size={20} />
            </button>
            <div>
              <h1 className="text-2xl font-bold">{currentBot?.name}</h1>
              <p className="text-xs text-gray-400">
                {currentBot?.strategy_type} | {currentBot?.symbols && currentBot.symbols.length > 1 ? `${currentBot.symbols.join(', ')}` : currentBot?.symbol} |{' '}
                <span className={currentBot?.is_active ? 'text-green-400' : 'text-gray-400'}>
                  {currentBot?.is_active ? 'Active' : 'Inactive'}
                </span>
                {currentBot?.is_pinned && (
                  <span className="text-yellow-400 ml-1">
                    <Lock size={12} className="inline" /> Frozen
                  </span>
                )}
              </p>
            </div>
            <button
              onClick={() => setShowEdit('bot')}
              className="p-2 hover:bg-slate-700 rounded-lg transition-colors text-gray-400 hover:text-white"
              title="Edit bot"
            >
              <Pencil size={16} />
            </button>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={async () => {
                if (!currentBot) return;
                await api.togglePin({
                  entity_type: 'bot',
                  entity_id: currentBot.id,
                  pinned: !currentBot.is_pinned,
                });
                loadData();
              }}
              className={`flex items-center gap-1 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
                currentBot?.is_pinned
                  ? 'bg-yellow-600/20 text-yellow-400 hover:bg-yellow-600/30'
                  : 'bg-slate-700 text-gray-400 hover:bg-slate-600'
              }`}
              title={currentBot?.is_pinned ? 'Unfreeze bot — parent account edits will affect this bot' : 'Freeze bot — protect from parent account recalculation'}
            >
              {currentBot?.is_pinned ? <Lock size={14} /> : <Unlock size={14} />}
              {currentBot?.is_pinned ? 'Frozen' : 'Freeze'}
            </button>
            <button onClick={loadData} className="p-2 hover:bg-slate-700 rounded-lg transition-colors">
              <RefreshCw size={16} />
            </button>
            <button
              onClick={() => setShowRangeRegenerate('bot')}
              className="flex items-center gap-2 px-4 py-2 bg-indigo-600 hover:bg-indigo-500 rounded-lg text-sm font-medium transition-colors"
              title="Generate or regenerate data only inside the selected period"
            >
              <Calendar size={16} /> Period Data
            </button>
            <button
              onClick={() => setShowRegenerate('bot')}
              className="flex items-center gap-2 px-4 py-2 bg-purple-600 hover:bg-purple-500 rounded-lg text-sm font-medium transition-colors"
              title="Regenerate trades while keeping locked stat values fixed"
            >
              <RefreshCw size={16} /> Regenerate
            </button>
            <button
              onClick={() => setShowGenerateTrades(true)}
              className="flex items-center gap-2 px-4 py-2 bg-yellow-600 hover:bg-yellow-500 rounded-lg text-sm font-medium transition-colors"
            >
              <Zap size={16} /> Generate Trades
            </button>
            <button
              onClick={() => setShowCreate('trade')}
              className="flex items-center gap-2 px-4 py-2 bg-blue-600 hover:bg-blue-500 rounded-lg text-sm font-medium transition-colors"
            >
              <Plus size={16} /> Add Trade
            </button>
            <button
              onClick={async () => {
                if (currentBot && confirm('Delete this bot?')) {
                  await api.deleteBot(currentBot.id);
                  handleBack();
                }
              }}
              className="p-2 hover:bg-slate-700 rounded-lg text-gray-400 hover:text-red-400 transition-colors"
            >
              <Trash2 size={16} />
            </button>
          </div>
        </div>

        {/* Top-level editable stats */}
        {stats && (
          <div className="mb-4">
            <EditableStatsCard
              stats={stats}
              title="Bot Statistics"
              entityType="bot"
              entityId={view.botId}
              pinnedStats={currentBot?.pinned_stats || []}
              pinnedStatValues={currentBot?.pinned_stat_values || {}}
              onRecalculated={loadData}
            />
          </div>
        )}

        {/* Per-Symbol P&L Breakdown */}
        {stats && stats.total_trades > 0 && (
          <div className="mb-4">
            <SymbolPnlView key={refreshKey} botId={view.botId} range={range} onRefresh={loadData} />
          </div>
        )}

        {/* Period P&L Breakdown */}
        {stats && stats.total_trades > 0 && (
          <div className="mb-4">
            <PeriodPnlView key={refreshKey} entityType="bot" entityId={view.botId} range={range} onRecalculated={loadData} />
          </div>
        )}

        {/* P&L Chart */}
        {pnlRecords.length > 0 && (
          <div className="bg-slate-800 rounded-lg border border-slate-700 p-4 mb-4">
            <h3 className="text-sm font-medium text-gray-400 mb-3">P&L Charts</h3>
            <PnlChart records={pnlRecords} />
          </div>
        )}

        {/* Trades Table */}
        <div className="bg-slate-800 rounded-lg border border-slate-700 p-4">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-medium text-gray-400">
              Trades ({trades.length})
            </h3>
          </div>
          <TradeTable trades={trades} botId={view.botId} onRefresh={loadData} />
        </div>

        {showCreate === 'trade' && (
          <CreateTradeDialog
            botId={view.botId}
            defaultSymbol={currentBot?.symbol || 'BTC/USDT'}
            onClose={() => setShowCreate(null)}
            onCreated={loadData}
          />
        )}

        {showGenerateTrades && (
          <GenerateTradesDialog
            botId={view.botId}
            botSymbol={currentBot?.symbol || 'BTC/USDT'}
            onClose={() => setShowGenerateTrades(false)}
            onGenerated={loadData}
          />
        )}

        {showEdit === 'bot' && currentBot && (
          <EditBotDialog
            bot={{
              name: currentBot.name,
              strategy_type: currentBot.strategy_type,
              symbol: currentBot.symbol,
              symbols: currentBot.symbols,
              is_active: currentBot.is_active,
            }}
            accountExchange={currentAccount?.exchange || 'bitget_futures'}
            onSubmit={async (data) => {
              await api.updateBot(currentBot.id, {
                name: data.name,
                strategy_type: data.strategy_type,
                symbol: data.symbol,
                symbols: data.symbols,
                is_active: data.is_active,
              });
              loadData();
            }}
            onClose={() => setShowEdit(null)}
          />
        )}

        {showRegenerate === 'bot' && currentBot && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
            <div className="bg-slate-800 rounded-lg border border-slate-700 p-6 w-full max-w-md">
              <h2 className="text-lg font-bold mb-4">Regenerate Stats</h2>
              <p className="text-sm text-gray-400 mb-4">
                This will delete all unpinned trades and generate new ones.
                {currentBot.pinned_stats.length > 0 ? (
                  <span> Locked values will be preserved as constraints.</span>
                ) : (
                  <span> No stats are currently locked — all values will be regenerated freely. Lock stats first to preserve specific values.</span>
                )}
              </p>

              {currentBot.pinned_stats.length > 0 && stats && (
                <div className="bg-slate-700/50 rounded-lg p-3 mb-4">
                  <p className="text-xs text-yellow-400 font-medium mb-2 flex items-center gap-1">
                    <Lock size={12} /> Values that will be preserved:
                  </p>
                  <div className="space-y-1">
                    {currentBot.pinned_stats.map((field) => {
                      const computedValue = (stats as unknown as Record<string, number>)[field];
                      const constraintVal = currentBot.pinned_stat_values?.[field];
                      const displayValue = constraintVal ?? computedValue;
                      const label = field.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
                      return (
                        <div key={field} className="flex justify-between text-sm">
                          <span className="text-gray-300">{label}</span>
                          <span className="text-yellow-400 font-mono">
                            {typeof displayValue === 'number' ? displayValue.toLocaleString(undefined, { maximumFractionDigits: 4 }) : 'N/A'}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              <div className="flex justify-end gap-3">
                <button
                  onClick={() => setShowRegenerate(false)}
                  className="px-4 py-2 bg-slate-700 hover:bg-slate-600 rounded-lg text-sm transition-colors"
                  disabled={regenerating}
                >
                  Cancel
                </button>
                <button
                  onClick={async () => {
                    setRegenerating(true);
                    try {
                      await api.regenerateBot(currentBot.id);
                      loadData();
                    } catch (e) {
                      console.error('Regeneration failed:', e);
                      alert(`Regeneration failed: ${e instanceof Error ? e.message : 'Unknown error'}`);
                    } finally {
                      setRegenerating(false);
                      setShowRegenerate(false);
                    }
                  }}
                  disabled={regenerating}
                  className="flex items-center gap-2 px-4 py-2 bg-purple-600 hover:bg-purple-500 disabled:bg-purple-800 disabled:text-gray-400 rounded-lg text-sm font-medium transition-colors"
                >
                  {regenerating ? (
                    <>
                      <RefreshCw size={14} className="animate-spin" /> Regenerating...
                    </>
                  ) : (
                    <>
                      <RefreshCw size={14} /> Regenerate
                    </>
                  )}
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    );
  };

  return (
    <div className="min-h-screen bg-slate-900">
      {/* Header */}
      <header className="bg-slate-800/50 border-b border-slate-700 px-6 py-3">
        <div className="max-w-7xl mx-auto flex items-center justify-between">
          <div className="flex items-center gap-3">
            <TrendingUp size={24} className="text-blue-400" />
            <h1 className="text-lg font-bold">
              <span className="text-blue-400">Faide</span> Trader
            </h1>
            <span className="text-xs text-gray-500 bg-slate-700 px-2 py-0.5 rounded">Simulator</span>
          </div>
          <div className="flex items-center gap-4 text-sm text-gray-400">
            <DateRangePicker value={range} onChange={setRange} />
            <button
              onClick={() => setShowMarketImport(true)}
              className="flex items-center gap-1 hover:text-blue-400 transition-colors"
            >
              <Download size={14} />
              Import Data
            </button>
            <span className="flex items-center gap-1">
              <BarChart3 size={14} />
              Simulator
            </span>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="max-w-7xl mx-auto px-6 py-6">
        {renderBreadcrumb()}

        {rangeInvalid && (
          <div className="flex items-center gap-2 mb-4 px-3 py-2 bg-red-600/10 border border-red-500/40 rounded-lg text-sm">
            <Calendar size={14} className="text-red-300" />
            <span className="text-red-100">
              Invalid period: <span className="font-medium">{periodLabel(range)}</span> starts after it ends. Fix the From/To dates to see data.
            </span>
            <button onClick={() => setRange({})} className="ml-auto text-xs text-red-200 hover:text-white underline">
              Show all time
            </button>
          </div>
        )}

        {!rangeInvalid && (range.start || range.end) && (
          <div className="flex items-center gap-2 mb-4 px-3 py-2 bg-blue-600/10 border border-blue-500/40 rounded-lg text-sm">
            <Calendar size={14} className="text-blue-300" />
            <span className="text-blue-100">
              Showing <span className="font-medium">{periodLabel(range)}</span> — stats, tables, P&amp;L and charts are limited to this period.
            </span>
            <button onClick={() => setRange({})} className="ml-auto text-xs text-blue-300 hover:text-white underline">
              Show all time
            </button>
          </div>
        )}

        {loadError && !rangeInvalid && (
          <div className="flex items-center gap-2 mb-4 px-3 py-2 bg-red-600/10 border border-red-500/40 rounded-lg text-sm">
            <span className="text-red-100">Could not load this view: {loadError}</span>
            <button onClick={loadData} className="ml-auto text-xs text-red-200 hover:text-white underline">
              Retry
            </button>
          </div>
        )}

        {loading && (
          <div className="flex items-center justify-center py-4">
            <RefreshCw size={20} className="animate-spin text-blue-400" />
          </div>
        )}

        {!rangeInvalid && view.type === 'portfolios' && renderPortfolios()}
        {!rangeInvalid && view.type === 'portfolio' && renderPortfolioDetail()}
        {!rangeInvalid && view.type === 'account' && renderAccountDetail()}
        {!rangeInvalid && view.type === 'bot' && renderBotDetail()}
      </main>

      {showMarketImport && (
        <MarketDataImportDialog
          onClose={() => setShowMarketImport(false)}
          onImported={loadData}
        />
      )}

      {showRangeRegenerate && view.type !== 'portfolios' && (
        <RangeRegenerateDialog
          entityType={showRangeRegenerate}
          entityId={
            showRangeRegenerate === 'bot' && view.type === 'bot'
              ? view.botId
              : showRangeRegenerate === 'account' && (view.type === 'account' || view.type === 'bot')
                ? view.accountId
                : view.portfolioId
          }
          range={range}
          onRangeChange={setRange}
          onClose={() => setShowRangeRegenerate(false)}
          onDone={() => {
            setRefreshKey((k) => k + 1);
            loadData();
          }}
        />
      )}
    </div>
  );
}

export default App;
