using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.Threading;
using System.Threading.Tasks;
using ICore;
using PbSdk;

namespace PbSdkConsole
{
    internal class DispatcherSlotEventsReceiver : IDispatcherSlotEventsReceiver
    {
        public IDispatcherSlot Slot { get; }
        public event Action<string>? Log;
        public event Action<DispatcherSlotEventsReceiver>? CanCreateLayers;

        private readonly Dictionary<object, FinDataViewModel> _finData = new();

        public DispatcherSlotEventsReceiver(IDispatcherSlot slot)
        {
            Slot = slot;
            slot.AddDispatcherSlotEventsReceiver(this);
        }

        private void WriteLog(string msg) => Log?.Invoke(msg);

        // ---- подключение ----

        public void OnConnected(IDispatcherSlot sender)
            => WriteLog($"Slot: {sender.PublicServerInfo?.StockLongName}: connected");

        public void OnDisconnected(IDispatcherSlot sender)
        {
            WriteLog($"Slot: {sender.PublicServerInfo?.StockLongName}: disconnected");
            ClearFinData();
        }

        public void OnDisposed(IDispatcherSlot sender)
        {
            WriteLog($"Slot: {sender.PublicServerInfo?.StockLongName}: disposed");
            ClearFinData();
        }

        public void OnConnectionFailed(IDispatcherSlot sender, string reason)
            => WriteLog($"Slot: {sender.PublicServerInfo?.StockLongName}: connection failed: {reason}");

        // ---- справочник контрактов ----

        public Task OnContractsTableUpdatedAsync(IDispatcherSlot sender, CancellationToken ct)
        {
            WriteLog($"Slot: {sender.PublicServerInfo?.StockLongName}: contracts table updated");
            CanCreateLayers?.Invoke(this);
            return Task.CompletedTask;
        }

        // ---- финансы ----

        public void OnFinDataUpdate(IDispatcherSlot sender, object updateKey, IFinDataUpdate update)
        {
            if (!_finData.TryGetValue(updateKey, out var model))
            {
                model = new FinDataViewModel();
                _finData[updateKey] = model;
            }

            var schema = sender.FinDataUpdateSchema;

            if (schema.HasFlag(FinDataUpdateType.TotalAssets) && update.TotalAssets.HasValue)
                model.TotalAssets = (double)update.TotalAssets.Value;

            if (schema.HasFlag(FinDataUpdateType.FreeAssets) && update.FreeAssets.HasValue)
                model.FreeAssets = (double)update.FreeAssets.Value;

            if (schema.HasFlag(FinDataUpdateType.BlockedAssets) && update.BlockedAssets.HasValue)
                model.BlockedAssets = (double)update.BlockedAssets.Value;

            if (schema.HasFlag(FinDataUpdateType.PnL) && update.PnL.HasValue)
                model.PnL = (double)update.PnL.Value;

            if (schema.HasFlag(FinDataUpdateType.Commission) && update.Commission.HasValue)
                model.Commission = (double)update.Commission.Value;

            // строка для парсинга в Program.cs (TryParseFin)
            WriteLog($"Slot: Currency: TotalAssets: {model.TotalAssets?.ToString() ?? "-"} ; FreeAssets: {model.FreeAssets?.ToString() ?? "-"} ; BlockedAssets: {model.BlockedAssets?.ToString() ?? "-"} ; PnL: {model.PnL?.ToString() ?? "-"} ; Commission: {model.Commission?.ToString() ?? "-"}");
        }

        public void ClearFinData() => _finData.Clear();

        // ---- скринер ----

        public void OnTickersScreenerUpdate(IDispatcherSlot sender, ITickersScreener screener, List<IWatchlist> watchlists)
        {
            // не используется
        }

        // ---- репликации слоёв ----

        public void OnLayerReplicationsBegin(IDispatcherSlot sender, ILayer layer)
        {
            // не используется
        }

        public void OnLayerReplicationsEnd(IDispatcherSlot sender, ILayer layer)
        {
            // не используется
        }

        // ---- сделки / позиции / заявки на уровне слота ----

        public void OnTrade(IDispatcherSlot sender, ILayer layer, TradeData trade)
        {
            // не используется (есть в LayerEventsReceiver)
        }

        public void OnTradesPosition(IDispatcherSlot sender, ILayer layer, ITradesPositionData data)
        {
            // не используется
        }

        public void OnClosingTrade(IDispatcherSlot sender, ILayer layer, ClosingTradeData data)
        {
            // не используется
        }

        public void OnPositionUpdate(IDispatcherSlot sender, ILayer layer, double price, decimal amount)
        {
            // не используется
        }

        public void OnLimitOrdersChanged(IDispatcherSlot sender, ILayer layer, ReadOnlyCollection<LimitOrder> orders)
        {
            // не используется
        }

        public void OnStopOrdersChanged(IDispatcherSlot sender, ILayer layer, ReadOnlyCollection<StopOrder> orders)
        {
            // не используется
        }

        // ---- прочее ----

        public void OnPoolOperationResult(IDispatcherSlot sender, bool success, string message)
            => WriteLog($"Slot: pool: {success} {message}");

        public void OnTopProfiters(IDispatcherSlot sender, object key, List<string> names, List<double> values)
        {
            // не используется
        }

        public void OnDiaryGuidReceived(IDispatcherSlot sender, string guid)
            => WriteLog($"Slot: diary guid: {guid}");
    }

    internal class FinDataViewModel
    {
        public double? TotalAssets { get; set; }
        public double? FreeAssets { get; set; }
        public double? BlockedAssets { get; set; }
        public double? PnL { get; set; }
        public double? Commission { get; set; }
    }
}