# -*- coding: utf-8 -*-
"""
===================================
趋势交易分析器 - 基于用户交易理念
===================================

交易理念核心原则：
1. 严进策略 - 不追高，追求每笔交易成功率
2. 趋势交易 - MA5>MA10>MA20 多头排列，顺势而为
3. 效率优先 - 关注筹码结构好的股票
4. 买点偏好 - 在 MA5/MA10 附近回踩买入

技术标准：
- 多头排列：MA5 > MA10 > MA20
- 乖离率：(Close - MA5) / MA5 < 5%（不追高）
- 量能形态：缩量回调优先
"""

import logging
import math
from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional
from enum import Enum

import pandas as pd
import numpy as np

from src.config import get_config
from src.schemas.decision_scale import signal_key_for_score

logger = logging.getLogger(__name__)


class TrendStatus(Enum):
    """趋势状态枚举"""
    STRONG_BULL = "强势多头"      # MA5 > MA10 > MA20，且间距扩大
    BULL = "多头排列"             # MA5 > MA10 > MA20
    WEAK_BULL = "弱势多头"        # MA5 > MA10，但 MA10 < MA20
    CONSOLIDATION = "盘整"        # 均线缠绕
    WEAK_BEAR = "弱势空头"        # MA5 < MA10，但 MA10 > MA20
    BEAR = "空头排列"             # MA5 < MA10 < MA20
    STRONG_BEAR = "强势空头"      # MA5 < MA10 < MA20，且间距扩大


class VolumeStatus(Enum):
    """量能状态枚举"""
    HEAVY_VOLUME_UP = "放量上涨"       # 量价齐升
    HEAVY_VOLUME_DOWN = "放量下跌"     # 放量杀跌
    SHRINK_VOLUME_UP = "缩量上涨"      # 无量上涨
    SHRINK_VOLUME_DOWN = "缩量回调"    # 缩量回调（好）
    NORMAL = "量能正常"


class BuySignal(Enum):
    """买入信号枚举"""
    STRONG_BUY = "强烈买入"       # 多条件满足
    BUY = "买入"                  # 基本条件满足
    HOLD = "持有"                 # 已持有可继续
    WAIT = "观望"                 # 等待更好时机
    SELL = "卖出"                 # 趋势转弱
    STRONG_SELL = "强烈卖出"      # 趋势破坏


class MACDStatus(Enum):
    """MACD状态枚举"""
    GOLDEN_CROSS_ZERO = "零轴上金叉"      # DIF上穿DEA，且在零轴上方
    GOLDEN_CROSS = "金叉"                # DIF上穿DEA
    BULLISH = "多头"                    # DIF>DEA>0
    CROSSING_UP = "上穿零轴"             # DIF上穿零轴
    CROSSING_DOWN = "下穿零轴"           # DIF下穿零轴
    BEARISH = "空头"                    # DIF<DEA<0
    DEATH_CROSS = "死叉"                # DIF下穿DEA


class RSIStatus(Enum):
    """RSI状态枚举"""
    OVERBOUGHT = "超买"        # RSI > 70
    STRONG_BUY = "强势买入"    # 50 < RSI < 70
    NEUTRAL = "中性"          # 40 <= RSI <= 60
    WEAK = "弱势"             # 30 < RSI < 40
    OVERSOLD = "超卖"         # RSI < 30


_EU_BENCHMARK_SUFFIXES = (
    ".DE", ".PA", ".AS", ".L", ".MI", ".MC", ".SW", ".BR",
    ".VI", ".CO", ".ST", ".HE", ".OL", ".LS", ".IR",
)


def benchmark_for_stock(code: str) -> Optional[str]:
    """Return the canonical index benchmark symbol for a given ticker, or None for indices themselves."""
    sym = (code or "").strip().upper()
    if not sym:
        return None
    if sym in {"SPY", "QQQ", "IWM", "XU100.IS", "000300.SS", "^GSPC", "^NDX", "^DJI"}:
        return None
    if sym.endswith(".IS"):
        return "XU100.IS"
    if sym.endswith((".SS", ".SZ", ".BJ")):
        return "000300.SS"
    if sym.endswith(_EU_BENCHMARK_SUFFIXES):
        return "SPY"
    if sym.endswith(("-USD", "USDT")):
        return "BTC-USD" if sym != "BTC-USD" else None
    return "SPY"


@dataclass
class TrendAnalysisResult:
    """趋势分析结果"""
    code: str
    
    # 趋势判断
    trend_status: TrendStatus = TrendStatus.CONSOLIDATION
    ma_alignment: str = ""           # 均线排列描述
    trend_strength: float = 0.0      # 趋势强度 0-100
    
    # 均线数据
    ma5: float = 0.0
    ma10: float = 0.0
    ma20: float = 0.0
    ma60: float = 0.0
    current_price: float = 0.0
    
    # 乖离率（与 MA5 的偏离度）
    bias_ma5: float = 0.0            # (Close - MA5) / MA5 * 100
    bias_ma10: float = 0.0
    bias_ma20: float = 0.0
    
    # 量能分析
    volume_status: VolumeStatus = VolumeStatus.NORMAL
    volume_ratio_5d: float = 0.0     # 当日成交量/5日均量
    volume_trend: str = ""           # 量能趋势描述
    
    # 支撑压力
    support_ma5: bool = False        # MA5 是否构成支撑
    support_ma10: bool = False       # MA10 是否构成支撑
    resistance_levels: List[float] = field(default_factory=list)
    support_levels: List[float] = field(default_factory=list)

    # MACD 指标
    macd_dif: float = 0.0          # DIF 快线
    macd_dea: float = 0.0          # DEA 慢线
    macd_bar: float = 0.0           # MACD 柱状图
    macd_status: MACDStatus = MACDStatus.BULLISH
    macd_signal: str = ""            # MACD 信号描述

    # RSI 指标
    rsi_6: float = 0.0              # RSI(6) 短期
    rsi_12: float = 0.0             # RSI(12) 中期
    rsi_24: float = 0.0             # RSI(24) 长期
    rsi_status: RSIStatus = RSIStatus.NEUTRAL
    rsi_signal: str = ""              # RSI 信号描述

    # 买入信号
    buy_signal: BuySignal = BuySignal.WAIT
    signal_score: int = 0            # 综合评分 0-100
    signal_reasons: List[str] = field(default_factory=list)
    risk_factors: List[str] = field(default_factory=list)

    # A: Universal OHLCV capital-flow proxy (CMF20 + MFI14 + OBV)
    cmf_20: Optional[float] = None
    mfi_14: Optional[float] = None
    obv_delta_5d: Optional[float] = None
    obv_delta_10d: Optional[float] = None
    ohlcv_flow_bias: str = "unavailable"   # inflow | outflow | neutral | unavailable
    ohlcv_flow_label: str = ""

    # B: Volatility (ATR), trend strength (ADX), Bollinger squeeze, weekly alignment & Relative Strength
    atr_14: Optional[float] = None
    atr_pct: Optional[float] = None
    suggested_stop_loss: Optional[float] = None
    suggested_take_profit: Optional[float] = None
    adx_14: Optional[float] = None
    plus_di_14: Optional[float] = None
    minus_di_14: Optional[float] = None
    bb_bandwidth_pct: Optional[float] = None
    bb_pct_b: Optional[float] = None
    bb_squeeze: bool = False
    weekly_trend: str = "UNKNOWN"          # BULLISH | BEARISH | NEUTRAL | UNKNOWN
    benchmark_code: Optional[str] = None
    rs_5d_diff: Optional[float] = None
    rs_20d_diff: Optional[float] = None
    rs_126d_diff: Optional[float] = None
    rs_12_1_diff: Optional[float] = None
    relative_strength_label: str = "UNKNOWN"  # OUTPERFORM | UNDERPERFORM | INLINE | UNKNOWN
    ma200: Optional[float] = None
    above_ma200: Optional[bool] = None
    bias_ma200: Optional[float] = None
    benchmark_above_ma200: Optional[bool] = None
    chandelier_stop: Optional[float] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'code': self.code,
            'trend_status': self.trend_status.value,
            'ma_alignment': self.ma_alignment,
            'trend_strength': self.trend_strength,
            'ma5': self.ma5,
            'ma10': self.ma10,
            'ma20': self.ma20,
            'ma60': self.ma60,
            'current_price': self.current_price,
            'bias_ma5': self.bias_ma5,
            'bias_ma10': self.bias_ma10,
            'bias_ma20': self.bias_ma20,
            'volume_status': self.volume_status.value,
            'volume_ratio_5d': self.volume_ratio_5d,
            'volume_trend': self.volume_trend,
            'support_ma5': self.support_ma5,
            'support_ma10': self.support_ma10,
            'support_levels': list(self.support_levels),
            'resistance_levels': list(self.resistance_levels),
            'buy_signal': self.buy_signal.value,
            'signal_score': self.signal_score,
            'signal_reasons': self.signal_reasons,
            'risk_factors': self.risk_factors,
            'macd_dif': self.macd_dif,
            'macd_dea': self.macd_dea,
            'macd_bar': self.macd_bar,
            'macd_status': self.macd_status.value,
            'macd_signal': self.macd_signal,
            'rsi_6': self.rsi_6,
            'rsi_12': self.rsi_12,
            'rsi_24': self.rsi_24,
            'rsi_status': self.rsi_status.value,
            'rsi_signal': self.rsi_signal,
            'cmf_20': self.cmf_20,
            'mfi_14': self.mfi_14,
            'obv_delta_5d': self.obv_delta_5d,
            'obv_delta_10d': self.obv_delta_10d,
            'ohlcv_flow_bias': self.ohlcv_flow_bias,
            'ohlcv_flow_label': self.ohlcv_flow_label,
            'atr_14': self.atr_14,
            'atr_pct': self.atr_pct,
            'suggested_stop_loss': self.suggested_stop_loss,
            'suggested_take_profit': self.suggested_take_profit,
            'adx_14': self.adx_14,
            'plus_di_14': self.plus_di_14,
            'minus_di_14': self.minus_di_14,
            'bb_bandwidth_pct': self.bb_bandwidth_pct,
            'bb_pct_b': self.bb_pct_b,
            'bb_squeeze': self.bb_squeeze,
            'weekly_trend': self.weekly_trend,
            'benchmark_code': self.benchmark_code,
            'rs_5d_diff': self.rs_5d_diff,
            'rs_20d_diff': self.rs_20d_diff,
            'rs_126d_diff': self.rs_126d_diff,
            'rs_12_1_diff': self.rs_12_1_diff,
            'relative_strength_label': self.relative_strength_label,
            'ma200': self.ma200,
            'above_ma200': self.above_ma200,
            'bias_ma200': self.bias_ma200,
            'benchmark_above_ma200': self.benchmark_above_ma200,
            'chandelier_stop': self.chandelier_stop,
        }


class StockTrendAnalyzer:
    """
    股票趋势分析器

    基于用户交易理念实现：
    1. 趋势判断 - MA5>MA10>MA20 多头排列
    2. 乖离率检测 - 不追高，偏离 MA5 超过 5% 不买
    3. 量能分析 - 偏好缩量回调
    4. 买点识别 - 回踩 MA5/MA10 支撑
    5. MACD 指标 - 趋势确认和金叉死叉信号
    6. RSI 指标 - 超买超卖判断
    """
    
    # 交易参数配置（BIAS_THRESHOLD 从 Config 读取，见 _generate_signal）
    VOLUME_SHRINK_RATIO = 0.7   # 缩量判断阈值（当日量/5日均量）
    VOLUME_HEAVY_RATIO = 1.5    # 放量判断阈值
    MA_SUPPORT_TOLERANCE = 0.02  # MA 支撑判断容忍度（2%）

    # MACD 参数（标准12/26/9）
    MACD_FAST = 12              # 快线周期
    MACD_SLOW = 26             # 慢线周期
    MACD_SIGNAL = 9             # 信号线周期

    # RSI 参数
    RSI_SHORT = 6               # 短期RSI周期
    RSI_MID = 12               # 中期RSI周期
    RSI_LONG = 24              # 长期RSI周期
    RSI_OVERBOUGHT = 70        # 超买阈值
    RSI_OVERSOLD = 30          # 超卖阈值
    
    def __init__(self):
        """初始化分析器"""
        pass
    
    def analyze(
        self,
        df: pd.DataFrame,
        code: str,
        benchmark_df: Optional[pd.DataFrame] = None,
    ) -> TrendAnalysisResult:
        """
        分析股票趋势
        
        Args:
            df: 包含 OHLCV 数据的 DataFrame
            code: 股票代码
            benchmark_df: 可选基准指数 OHLCV DataFrame（用于相对强弱 RS）
            
        Returns:
            TrendAnalysisResult 分析结果
        """
        result = TrendAnalysisResult(code=code)
        
        if df is None or df.empty or len(df) < 20:
            logger.warning(f"{code} 数据不足，无法进行趋势分析")
            result.risk_factors.append("数据不足，无法完成分析")
            return result
        
        # 确保数据按日期排序
        df = df.sort_values('date').reset_index(drop=True)
        
        # 计算均线
        df = self._calculate_mas(df)

        # 计算 MACD 和 RSI
        df = self._calculate_macd(df)
        df = self._calculate_rsi(df)

        # 获取最新数据
        latest = df.iloc[-1]
        result.current_price = float(latest['close'])
        result.ma5 = float(latest['MA5'])
        result.ma10 = float(latest['MA10'])
        result.ma20 = float(latest['MA20'])
        result.ma60 = float(latest.get('MA60', 0))

        # 1. 趋势判断
        self._analyze_trend(df, result)

        # 2. 乖离率计算
        self._calculate_bias(result)

        # 3. 量能分析
        self._analyze_volume(df, result)

        # 4. 支撑压力分析
        self._analyze_support_resistance(df, result)

        # 5. MACD 分析
        self._analyze_macd(df, result)

        # 6. RSI 分析
        self._analyze_rsi(df, result)

        # 6b. 通用量价资金流代理 (CMF20 + MFI14 + OBV)
        self._analyze_ohlcv_capital_flow(df, result)

        # 6c. 波动率 ATR(14)、趋势强度 ADX(14)、布林带收敛、周线趋势与相对强弱 RS
        self._analyze_volatility_atr(df, result)
        self._analyze_adx(df, result)
        self._analyze_bollinger(df, result)
        self._analyze_weekly_trend(df, result)
        self._analyze_relative_strength(df, benchmark_df, code, result)

        # 7. 生成买入信号
        self._generate_signal(result)

        return result
    
    def _calculate_mas(self, df: pd.DataFrame) -> pd.DataFrame:
        """计算均线"""
        df = df.copy()
        df['MA5'] = df['close'].rolling(window=5).mean()
        df['MA10'] = df['close'].rolling(window=10).mean()
        df['MA20'] = df['close'].rolling(window=20).mean()
        if len(df) >= 60:
            df['MA60'] = df['close'].rolling(window=60).mean()
        else:
            df['MA60'] = df['MA20']  # 数据不足时使用 MA20 替代
        return df

    def _calculate_macd(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        计算 MACD 指标

        公式：
        - EMA(12)：12日指数移动平均
        - EMA(26)：26日指数移动平均
        - DIF = EMA(12) - EMA(26)
        - DEA = EMA(DIF, 9)
        - MACD = (DIF - DEA) * 2
        """
        df = df.copy()

        # 计算快慢线 EMA
        ema_fast = df['close'].ewm(span=self.MACD_FAST, adjust=False).mean()
        ema_slow = df['close'].ewm(span=self.MACD_SLOW, adjust=False).mean()

        # 计算快线 DIF
        df['MACD_DIF'] = ema_fast - ema_slow

        # 计算信号线 DEA
        df['MACD_DEA'] = df['MACD_DIF'].ewm(span=self.MACD_SIGNAL, adjust=False).mean()

        # 计算柱状图
        df['MACD_BAR'] = (df['MACD_DIF'] - df['MACD_DEA']) * 2

        return df

    def _calculate_rsi(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        计算 RSI 指标（Wilder's EMA / SMMA 口径）

        公式：
        - avg_gain / avg_loss 使用 ewm(alpha=1/period, adjust=False)
        - RS = avg_gain / avg_loss
        - RSI = 100 - (100 / (1 + RS))
        """
        df = df.copy()

        for period in [self.RSI_SHORT, self.RSI_MID, self.RSI_LONG]:
            # 计算价格变化
            delta = df['close'].diff()

            # 分离上涨和下跌
            gain = delta.where(delta > 0, 0)
            loss = -delta.where(delta < 0, 0)

            # 使用 Wilder's EMA / SMMA 口径，与常见 RSI 图表工具保持一致。
            avg_gain = gain.ewm(alpha=1 / period, adjust=False).mean()
            avg_loss = loss.ewm(alpha=1 / period, adjust=False).mean()

            # 计算 RS 和 RSI
            rs = avg_gain / avg_loss
            rsi = 100 - (100 / (1 + rs))

            # 填充 NaN 值
            rsi = rsi.fillna(50)  # 默认中性值

            # 添加到 DataFrame
            col_name = f'RSI_{period}'
            df[col_name] = rsi

        return df
    
    def _analyze_trend(self, df: pd.DataFrame, result: TrendAnalysisResult) -> None:
        """
        分析趋势状态
        
        核心逻辑：判断均线排列和趋势强度
        """
        ma5, ma10, ma20 = result.ma5, result.ma10, result.ma20
        
        # 判断均线排列
        if ma5 > ma10 > ma20:
            # 检查间距是否在扩大（强势）
            prev = df.iloc[-5] if len(df) >= 5 else df.iloc[-1]
            prev_spread = (prev['MA5'] - prev['MA20']) / prev['MA20'] * 100 if prev['MA20'] > 0 else 0
            curr_spread = (ma5 - ma20) / ma20 * 100 if ma20 > 0 else 0
            
            if curr_spread > prev_spread and curr_spread > 5:
                result.trend_status = TrendStatus.STRONG_BULL
                result.ma_alignment = "强势多头排列，均线发散上行"
                result.trend_strength = 90
            else:
                result.trend_status = TrendStatus.BULL
                result.ma_alignment = "多头排列 MA5>MA10>MA20"
                result.trend_strength = 75
                
        elif ma5 > ma10 and ma10 <= ma20:
            result.trend_status = TrendStatus.WEAK_BULL
            result.ma_alignment = "弱势多头，MA5>MA10 但 MA10≤MA20"
            result.trend_strength = 55
            
        elif ma5 < ma10 < ma20:
            prev = df.iloc[-5] if len(df) >= 5 else df.iloc[-1]
            prev_spread = (prev['MA20'] - prev['MA5']) / prev['MA5'] * 100 if prev['MA5'] > 0 else 0
            curr_spread = (ma20 - ma5) / ma5 * 100 if ma5 > 0 else 0
            
            if curr_spread > prev_spread and curr_spread > 5:
                result.trend_status = TrendStatus.STRONG_BEAR
                result.ma_alignment = "强势空头排列，均线发散下行"
                result.trend_strength = 10
            else:
                result.trend_status = TrendStatus.BEAR
                result.ma_alignment = "空头排列 MA5<MA10<MA20"
                result.trend_strength = 25
                
        elif ma5 < ma10 and ma10 >= ma20:
            result.trend_status = TrendStatus.WEAK_BEAR
            result.ma_alignment = "弱势空头，MA5<MA10 但 MA10≥MA20"
            result.trend_strength = 40
            
        else:
            result.trend_status = TrendStatus.CONSOLIDATION
            result.ma_alignment = "均线缠绕，趋势不明"
            result.trend_strength = 50
    
    def _calculate_bias(self, result: TrendAnalysisResult) -> None:
        """
        计算乖离率
        
        乖离率 = (现价 - 均线) / 均线 * 100%
        
        严进策略：乖离率超过 5% 不追高
        """
        price = result.current_price
        
        if result.ma5 > 0:
            result.bias_ma5 = (price - result.ma5) / result.ma5 * 100
        if result.ma10 > 0:
            result.bias_ma10 = (price - result.ma10) / result.ma10 * 100
        if result.ma20 > 0:
            result.bias_ma20 = (price - result.ma20) / result.ma20 * 100
    
    def _analyze_volume(self, df: pd.DataFrame, result: TrendAnalysisResult) -> None:
        """
        分析量能
        
        偏好：缩量回调 > 放量上涨 > 缩量上涨 > 放量下跌
        """
        if len(df) < 5:
            return
        
        latest = df.iloc[-1]
        vol_5d_avg = df['volume'].iloc[-6:-1].mean()
        
        if vol_5d_avg > 0:
            result.volume_ratio_5d = float(latest['volume']) / vol_5d_avg
        
        # 判断价格变化
        prev_close = df.iloc[-2]['close']
        price_change = (latest['close'] - prev_close) / prev_close * 100
        
        # 量能状态判断
        if result.volume_ratio_5d >= self.VOLUME_HEAVY_RATIO:
            if price_change > 0:
                result.volume_status = VolumeStatus.HEAVY_VOLUME_UP
                result.volume_trend = "放量上涨，多头力量强劲"
            else:
                result.volume_status = VolumeStatus.HEAVY_VOLUME_DOWN
                result.volume_trend = "放量下跌，注意风险"
        elif result.volume_ratio_5d <= self.VOLUME_SHRINK_RATIO:
            if price_change > 0:
                result.volume_status = VolumeStatus.SHRINK_VOLUME_UP
                result.volume_trend = "缩量上涨，上攻动能不足"
            else:
                result.volume_status = VolumeStatus.SHRINK_VOLUME_DOWN
                result.volume_trend = "缩量回调，洗盘特征明显（好）"
        else:
            result.volume_status = VolumeStatus.NORMAL
            result.volume_trend = "量能正常"
    
    def _analyze_support_resistance(self, df: pd.DataFrame, result: TrendAnalysisResult) -> None:
        """
        分析支撑压力位
        
        买点偏好：回踩 MA5/MA10 获得支撑
        """
        price = result.current_price
        
        # 检查是否在 MA5 附近获得支撑
        if result.ma5 > 0:
            ma5_distance = abs(price - result.ma5) / result.ma5
            if ma5_distance <= self.MA_SUPPORT_TOLERANCE and price >= result.ma5:
                result.support_ma5 = True
                result.support_levels.append(result.ma5)
        
        # 检查是否在 MA10 附近获得支撑
        if result.ma10 > 0:
            ma10_distance = abs(price - result.ma10) / result.ma10
            if ma10_distance <= self.MA_SUPPORT_TOLERANCE and price >= result.ma10:
                result.support_ma10 = True
                if result.ma10 not in result.support_levels:
                    result.support_levels.append(result.ma10)
        
        # MA20 作为重要支撑
        if result.ma20 > 0 and price >= result.ma20:
            result.support_levels.append(result.ma20)
        
        # 近期高点作为压力
        if len(df) >= 20:
            recent_high = df['high'].iloc[-20:].max()
            if recent_high > price:
                result.resistance_levels.append(recent_high)

    def _analyze_macd(self, df: pd.DataFrame, result: TrendAnalysisResult) -> None:
        """
        分析 MACD 指标

        核心信号：
        - 零轴上金叉：最强买入信号
        - 金叉：DIF 上穿 DEA
        - 死叉：DIF 下穿 DEA
        """
        if len(df) < self.MACD_SLOW:
            result.macd_signal = "数据不足"
            return

        latest = df.iloc[-1]
        prev = df.iloc[-2]

        # 获取 MACD 数据
        result.macd_dif = float(latest['MACD_DIF'])
        result.macd_dea = float(latest['MACD_DEA'])
        result.macd_bar = float(latest['MACD_BAR'])

        # 判断金叉死叉
        prev_dif_dea = prev['MACD_DIF'] - prev['MACD_DEA']
        curr_dif_dea = result.macd_dif - result.macd_dea

        # 金叉：DIF 上穿 DEA
        is_golden_cross = prev_dif_dea <= 0 and curr_dif_dea > 0

        # 死叉：DIF 下穿 DEA
        is_death_cross = prev_dif_dea >= 0 and curr_dif_dea < 0

        # 零轴穿越
        prev_zero = prev['MACD_DIF']
        curr_zero = result.macd_dif
        is_crossing_up = prev_zero <= 0 and curr_zero > 0
        is_crossing_down = prev_zero >= 0 and curr_zero < 0

        # 判断 MACD 状态
        if is_golden_cross and curr_zero > 0:
            result.macd_status = MACDStatus.GOLDEN_CROSS_ZERO
            result.macd_signal = "⭐ 零轴上金叉，强烈买入信号！"
        elif is_crossing_up:
            result.macd_status = MACDStatus.CROSSING_UP
            result.macd_signal = "⚡ DIF上穿零轴，趋势转强"
        elif is_golden_cross:
            result.macd_status = MACDStatus.GOLDEN_CROSS
            result.macd_signal = "✅ 金叉，趋势向上"
        elif is_death_cross:
            result.macd_status = MACDStatus.DEATH_CROSS
            result.macd_signal = "❌ 死叉，趋势向下"
        elif is_crossing_down:
            result.macd_status = MACDStatus.CROSSING_DOWN
            result.macd_signal = "⚠️ DIF下穿零轴，趋势转弱"
        elif result.macd_dif > 0 and result.macd_dea > 0:
            result.macd_status = MACDStatus.BULLISH
            result.macd_signal = "✓ 多头排列，持续上涨"
        elif result.macd_dif < 0 and result.macd_dea < 0:
            result.macd_status = MACDStatus.BEARISH
            result.macd_signal = "⚠ 空头排列，持续下跌"
        else:
            result.macd_status = MACDStatus.BULLISH
            result.macd_signal = " MACD 中性区域"

    def _analyze_rsi(self, df: pd.DataFrame, result: TrendAnalysisResult) -> None:
        """
        分析 RSI 指标

        核心判断：
        - RSI > 70：超买，谨慎追高
        - RSI < 30：超卖，关注反弹
        - 40-60：中性区域
        """
        if len(df) < self.RSI_LONG:
            result.rsi_signal = "数据不足"
            return

        latest = df.iloc[-1]

        # 获取 RSI 数据
        result.rsi_6 = float(latest[f'RSI_{self.RSI_SHORT}'])
        result.rsi_12 = float(latest[f'RSI_{self.RSI_MID}'])
        result.rsi_24 = float(latest[f'RSI_{self.RSI_LONG}'])

        # 以中期 RSI(12) 为主进行判断
        rsi_mid = result.rsi_12

        # 判断 RSI 状态
        if rsi_mid > self.RSI_OVERBOUGHT:
            result.rsi_status = RSIStatus.OVERBOUGHT
            result.rsi_signal = f"⚠️ RSI超买({rsi_mid:.1f}>70)，短期回调风险高"
        elif rsi_mid > 60:
            result.rsi_status = RSIStatus.STRONG_BUY
            result.rsi_signal = f"✅ RSI强势({rsi_mid:.1f})，多头力量充足"
        elif rsi_mid >= 40:
            result.rsi_status = RSIStatus.NEUTRAL
            result.rsi_signal = f" RSI中性({rsi_mid:.1f})，震荡整理中"
        elif rsi_mid >= self.RSI_OVERSOLD:
            result.rsi_status = RSIStatus.WEAK
            result.rsi_signal = f"⚡ RSI弱势({rsi_mid:.1f})，关注反弹"
        else:
            result.rsi_status = RSIStatus.OVERSOLD
            result.rsi_signal = f"⭐ RSI超卖({rsi_mid:.1f}<30)，反弹机会大"

    def _analyze_ohlcv_capital_flow(self, df: pd.DataFrame, result: TrendAnalysisResult) -> None:
        """Compute universal OHLCV accumulation/distribution metrics (CMF20, MFI14, OBV)."""
        if not {"high", "low", "close", "volume"}.issubset(df.columns):
            return
        high = pd.to_numeric(df["high"], errors="coerce")
        low = pd.to_numeric(df["low"], errors="coerce")
        close = pd.to_numeric(df["close"], errors="coerce")
        volume = pd.to_numeric(df["volume"], errors="coerce").fillna(0.0).clip(lower=0.0)

        recent_vol_sum = float(volume.tail(20).sum())
        if not math.isfinite(recent_vol_sum) or recent_vol_sum <= 0:
            result.ohlcv_flow_bias = "unavailable"
            return

        hl_span = (high - low).replace(0.0, np.nan)
        mfm = (((close - low) - (high - close)) / hl_span).fillna(0.0)
        mfv = mfm * volume

        cmf_window = min(20, len(df))
        vol_sum_w = float(volume.tail(cmf_window).sum())
        cmf_val = float(mfv.tail(cmf_window).sum() / vol_sum_w) if vol_sum_w > 0 else 0.0
        result.cmf_20 = round(cmf_val, 4)

        # MFI(14)
        if len(df) >= 15:
            tp = (high + low + close) / 3.0
            raw_mf = tp * volume
            tp_diff = tp.diff()
            pos_mf = raw_mf.where(tp_diff > 0, 0.0).tail(14).sum()
            neg_mf = raw_mf.where(tp_diff < 0, 0.0).tail(14).sum()
            if neg_mf > 0:
                mfi_val = 100.0 - (100.0 / (1.0 + float(pos_mf) / float(neg_mf)))
            elif pos_mf > 0:
                mfi_val = 100.0
            else:
                mfi_val = 50.0
            if math.isfinite(mfi_val):
                result.mfi_14 = round(mfi_val, 1)

        # OBV 5-day and 10-day delta
        direction = np.sign(close.diff().fillna(0.0))
        obv = (direction * volume).cumsum()
        if len(obv) >= 6:
            result.obv_delta_5d = round(float(obv.iloc[-1] - obv.iloc[-6]), 2)
        if len(obv) >= 11:
            result.obv_delta_10d = round(float(obv.iloc[-1] - obv.iloc[-11]), 2)

        cmf_v = result.cmf_20 or 0.0
        obv5 = result.obv_delta_5d
        obv10 = result.obv_delta_10d
        mfi_v = result.mfi_14

        obv_pos = (obv5 is not None and obv5 > 0) and (obv10 is None or obv10 >= 0)
        obv_neg = (obv5 is not None and obv5 < 0) and (obv10 is None or obv10 <= 0)

        if (cmf_v >= 0.05 and obv_pos) or (cmf_v >= 0.03 and mfi_v is not None and mfi_v >= 55.0 and obv_pos):
            result.ohlcv_flow_bias = "inflow"
            result.ohlcv_flow_label = "量价资金净流入 (CMF>0 且 OBV 上行)"
        elif (cmf_v <= -0.05 and obv_neg) or (cmf_v <= -0.03 and mfi_v is not None and mfi_v <= 45.0 and obv_neg):
            result.ohlcv_flow_bias = "outflow"
            result.ohlcv_flow_label = "量价资金净流出 (CMF<0 且 OBV 下行)"
        else:
            result.ohlcv_flow_bias = "neutral"
            result.ohlcv_flow_label = "量价资金多空均衡"

    def _analyze_volatility_atr(self, df: pd.DataFrame, result: TrendAnalysisResult) -> None:
        """Compute ATR(14), ATR%, and 2:1 volatility-scaled stop/target levels."""
        if len(df) < 15 or not {"high", "low", "close"}.issubset(df.columns):
            return
        high = pd.to_numeric(df["high"], errors="coerce")
        low = pd.to_numeric(df["low"], errors="coerce")
        close = pd.to_numeric(df["close"], errors="coerce")
        prev_close = close.shift(1)
        tr = pd.concat(
            [
                (high - low).abs(),
                (high - prev_close).abs(),
                (low - prev_close).abs(),
            ],
            axis=1,
        ).max(axis=1)
        atr_series = tr.ewm(alpha=1 / 14, adjust=False).mean()
        atr_val = float(atr_series.iloc[-1])
        price = result.current_price
        if math.isfinite(atr_val) and atr_val > 0 and price > 0:
            result.atr_14 = round(atr_val, 4)
            result.atr_pct = round(atr_val / price * 100.0, 2)
            stop_val = price - 2.0 * atr_val
            if stop_val > 0:
                result.suggested_stop_loss = round(stop_val, 2)
            result.suggested_take_profit = round(price + 4.0 * atr_val, 2)
            recent_hi = float(high.tail(20).max())
            if math.isfinite(recent_hi) and recent_hi > 0:
                ch_stop = max(recent_hi - 2.5 * atr_val, 0.0)
                if 0 < ch_stop < price:
                    result.chandelier_stop = round(ch_stop, 2)

        if len(close.dropna()) >= 200 and price > 0:
            ma200_val = float(close.dropna().tail(200).mean())
            if math.isfinite(ma200_val) and ma200_val > 0:
                result.ma200 = round(ma200_val, 4)
                result.above_ma200 = bool(price > ma200_val)
                result.bias_ma200 = round((price - ma200_val) / ma200_val * 100.0, 2)

    def _analyze_adx(self, df: pd.DataFrame, result: TrendAnalysisResult) -> None:
        """Compute Wilder ADX(14), +DI(14), and -DI(14) to measure trend vs. chop."""
        if len(df) < 28 or not {"high", "low", "close"}.issubset(df.columns):
            return
        high = pd.to_numeric(df["high"], errors="coerce")
        low = pd.to_numeric(df["low"], errors="coerce")
        close = pd.to_numeric(df["close"], errors="coerce")
        prev_close = close.shift(1)
        tr = pd.concat(
            [
                (high - low).abs(),
                (high - prev_close).abs(),
                (low - prev_close).abs(),
            ],
            axis=1,
        ).max(axis=1)

        up_move = high.diff()
        down_move = -low.diff()
        plus_dm = pd.Series(np.where((up_move > down_move) & (up_move > 0), up_move, 0.0), index=df.index)
        minus_dm = pd.Series(np.where((down_move > up_move) & (down_move > 0), down_move, 0.0), index=df.index)

        tr_14 = tr.ewm(alpha=1 / 14, adjust=False).mean().replace(0.0, np.nan)
        plus_di = 100.0 * plus_dm.ewm(alpha=1 / 14, adjust=False).mean() / tr_14
        minus_di = 100.0 * minus_dm.ewm(alpha=1 / 14, adjust=False).mean() / tr_14
        di_sum = (plus_di + minus_di).replace(0.0, np.nan)
        dx = 100.0 * (plus_di - minus_di).abs() / di_sum
        adx = dx.ewm(alpha=1 / 14, adjust=False).mean()

        adx_val = float(adx.iloc[-1])
        pdi_val = float(plus_di.iloc[-1])
        mdi_val = float(minus_di.iloc[-1])
        if math.isfinite(adx_val) and math.isfinite(pdi_val) and math.isfinite(mdi_val):
            result.adx_14 = round(adx_val, 1)
            result.plus_di_14 = round(pdi_val, 1)
            result.minus_di_14 = round(mdi_val, 1)

    def _analyze_bollinger(self, df: pd.DataFrame, result: TrendAnalysisResult) -> None:
        """Compute Bollinger(20, 2) bandwidth, %B, and volatility squeeze flag."""
        if len(df) < 20 or "close" not in df.columns:
            return
        close = pd.to_numeric(df["close"], errors="coerce")
        mid = close.rolling(20).mean()
        std = close.rolling(20).std(ddof=0)
        upper = mid + 2.0 * std
        lower = mid - 2.0 * std
        band_span = upper - lower
        bw = (band_span / mid.replace(0.0, np.nan)) * 100.0

        curr_bw = float(bw.iloc[-1])
        curr_span = float(band_span.iloc[-1])
        curr_lower = float(lower.iloc[-1])
        if math.isfinite(curr_bw):
            result.bb_bandwidth_pct = round(curr_bw, 2)
            recent_bw = bw.dropna().tail(20)
            low_quantile = float(recent_bw.quantile(0.25)) if len(recent_bw) >= 5 else curr_bw
            result.bb_squeeze = bool(curr_bw <= max(low_quantile, 6.0) and curr_bw <= 10.0)
        if math.isfinite(curr_span) and curr_span > 0 and math.isfinite(curr_lower):
            result.bb_pct_b = round((result.current_price - curr_lower) / curr_span, 2)

    def _analyze_weekly_trend(self, df: pd.DataFrame, result: TrendAnalysisResult) -> None:
        """Resample daily bars to weekly frequency for higher-timeframe trend alignment."""
        if "date" not in df.columns or "close" not in df.columns:
            return
        work = df[["date", "close"]].copy()
        work["date"] = pd.to_datetime(work["date"], errors="coerce")
        work["close"] = pd.to_numeric(work["close"], errors="coerce")
        work = work.dropna(subset=["date", "close"]).sort_values("date")
        if len(work) < 20:
            return
        weekly = work.set_index("date")["close"].resample("W-FRI").last().dropna()
        if len(weekly) < 4:
            return
        w_close = float(weekly.iloc[-1])
        prev_w = float(weekly.iloc[-2])
        w_ma4 = float(weekly.tail(4).mean())
        w_ma8 = float(weekly.tail(8).mean()) if len(weekly) >= 8 else w_ma4
        if w_close > w_ma4 and w_ma4 >= w_ma8 and w_close >= prev_w * 0.99:
            result.weekly_trend = "BULLISH"
        elif w_close < w_ma4 and w_ma4 <= w_ma8 and w_close <= prev_w * 1.01:
            result.weekly_trend = "BEARISH"
        else:
            result.weekly_trend = "NEUTRAL"

    def _analyze_relative_strength(
        self,
        df: pd.DataFrame,
        benchmark_df: Optional[pd.DataFrame],
        code: str,
        result: TrendAnalysisResult,
    ) -> None:
        """Compute 5d and 20d excess return against the stock's market benchmark."""
        bench_code = benchmark_for_stock(code)
        result.benchmark_code = bench_code
        if not bench_code or benchmark_df is None or benchmark_df.empty:
            return
        if "close" not in df.columns or "close" not in benchmark_df.columns:
            return

        s_close = pd.to_numeric(df["close"], errors="coerce").dropna()
        b_sorted = benchmark_df.sort_values("date") if "date" in benchmark_df.columns else benchmark_df
        b_close = pd.to_numeric(b_sorted["close"], errors="coerce").dropna()

        if len(s_close) >= 6 and len(b_close) >= 6:
            s5 = (float(s_close.iloc[-1]) / float(s_close.iloc[-6]) - 1.0) * 100.0
            b5 = (float(b_close.iloc[-1]) / float(b_close.iloc[-6]) - 1.0) * 100.0
            if math.isfinite(s5) and math.isfinite(b5):
                result.rs_5d_diff = round(s5 - b5, 2)

        if len(s_close) >= 21 and len(b_close) >= 21:
            s20 = (float(s_close.iloc[-1]) / float(s_close.iloc[-21]) - 1.0) * 100.0
            b20 = (float(b_close.iloc[-1]) / float(b_close.iloc[-21]) - 1.0) * 100.0
            if math.isfinite(s20) and math.isfinite(b20):
                result.rs_20d_diff = round(s20 - b20, 2)

        if len(s_close) >= 127 and len(b_close) >= 127:
            s126 = (float(s_close.iloc[-1]) / float(s_close.iloc[-127]) - 1.0) * 100.0
            b126 = (float(b_close.iloc[-1]) / float(b_close.iloc[-127]) - 1.0) * 100.0
            if math.isfinite(s126) and math.isfinite(b126):
                result.rs_126d_diff = round(s126 - b126, 2)

        if len(s_close) >= 253 and len(b_close) >= 253:
            # Academic 12-1M cross-sectional momentum (excludes recent 21-day short-term reversal)
            s_12_1 = (float(s_close.iloc[-22]) / float(s_close.iloc[-253]) - 1.0) * 100.0
            b_12_1 = (float(b_close.iloc[-22]) / float(b_close.iloc[-253]) - 1.0) * 100.0
            if math.isfinite(s_12_1) and math.isfinite(b_12_1):
                result.rs_12_1_diff = round(s_12_1 - b_12_1, 2)

        if len(b_close) >= 200:
            b_ma200 = float(b_close.tail(200).mean())
            if math.isfinite(b_ma200) and b_ma200 > 0:
                result.benchmark_above_ma200 = bool(float(b_close.iloc[-1]) > b_ma200)

        primary_rs = (
            result.rs_12_1_diff
            if result.rs_12_1_diff is not None
            else (result.rs_126d_diff if result.rs_126d_diff is not None else result.rs_20d_diff)
        )
        if primary_rs is not None:
            if primary_rs >= 2.0:
                result.relative_strength_label = "OUTPERFORM"
            elif primary_rs <= -2.0:
                result.relative_strength_label = "UNDERPERFORM"
            else:
                result.relative_strength_label = "INLINE"

    def _generate_signal(self, result: TrendAnalysisResult) -> None:
        """
        生成买入信号

        综合评分系统：
        - 趋势（30分）：多头排列得分高
        - 乖离率（20分）：接近 MA5 得分高
        - 量能（15分）：缩量回调得分高
        - 支撑（10分）：获得均线支撑得分高
        - MACD（15分）：金叉和多头得分高
        - RSI（10分）：超卖和强势得分高
        """
        score = 0
        reasons = []
        risks = []

        # === 趋势评分（30分）===
        trend_scores = {
            TrendStatus.STRONG_BULL: 30,
            TrendStatus.BULL: 26,
            TrendStatus.WEAK_BULL: 18,
            TrendStatus.CONSOLIDATION: 12,
            TrendStatus.WEAK_BEAR: 8,
            TrendStatus.BEAR: 4,
            TrendStatus.STRONG_BEAR: 0,
        }
        trend_score = trend_scores.get(result.trend_status, 12)
        score += trend_score

        if result.trend_status in [TrendStatus.STRONG_BULL, TrendStatus.BULL]:
            reasons.append(f"✅ {result.trend_status.value}，顺势做多")
        elif result.trend_status in [TrendStatus.BEAR, TrendStatus.STRONG_BEAR]:
            risks.append(f"⚠️ {result.trend_status.value}，不宜做多")

        # === 乖离率评分（20分，强势趋势补偿）===
        bias = result.bias_ma5
        if bias != bias or bias is None:  # NaN or None defense
            bias = 0.0
        base_threshold = get_config().bias_threshold

        # Strong trend compensation: relax threshold for STRONG_BULL with high strength
        trend_strength = result.trend_strength if result.trend_strength == result.trend_strength else 0.0
        if result.trend_status == TrendStatus.STRONG_BULL and (trend_strength or 0) >= 70:
            effective_threshold = base_threshold * 1.5
            is_strong_trend = True
        else:
            effective_threshold = base_threshold
            is_strong_trend = False

        if bias < 0:
            # Price below MA5 (pullback)
            if bias > -3:
                score += 20
                reasons.append(f"✅ 价格略低于MA5({bias:.1f}%)，回踩买点")
            elif bias > -5:
                score += 16
                reasons.append(f"✅ 价格回踩MA5({bias:.1f}%)，观察支撑")
            else:
                score += 8
                risks.append(f"⚠️ 乖离率过大({bias:.1f}%)，可能破位")
        elif bias < 2:
            score += 18
            reasons.append(f"✅ 价格贴近MA5({bias:.1f}%)，介入好时机")
        elif bias < base_threshold:
            score += 14
            reasons.append(f"⚡ 价格略高于MA5({bias:.1f}%)，可小仓介入")
        elif bias > effective_threshold:
            score += 4
            risks.append(
                f"❌ 乖离率过高({bias:.1f}%>{effective_threshold:.1f}%)，严禁追高！"
            )
        elif bias > base_threshold and is_strong_trend:
            score += 10
            reasons.append(
                f"⚡ 强势趋势中乖离率偏高({bias:.1f}%)，可轻仓追踪"
            )
        else:
            score += 4
            risks.append(
                f"❌ 乖离率过高({bias:.1f}%>{base_threshold:.1f}%)，严禁追高！"
            )

        # === 量能评分（15分）===
        volume_scores = {
            VolumeStatus.SHRINK_VOLUME_DOWN: 15,  # 缩量回调最佳
            VolumeStatus.HEAVY_VOLUME_UP: 12,     # 放量上涨次之
            VolumeStatus.NORMAL: 10,
            VolumeStatus.SHRINK_VOLUME_UP: 6,     # 无量上涨较差
            VolumeStatus.HEAVY_VOLUME_DOWN: 0,    # 放量下跌最差
        }
        vol_score = volume_scores.get(result.volume_status, 8)
        score += vol_score

        if result.volume_status == VolumeStatus.SHRINK_VOLUME_DOWN:
            reasons.append("✅ 缩量回调，主力洗盘")
        elif result.volume_status == VolumeStatus.HEAVY_VOLUME_DOWN:
            risks.append("⚠️ 放量下跌，注意风险")

        # === 支撑评分（10分）===
        if result.support_ma5:
            score += 5
            reasons.append("✅ MA5支撑有效")
        if result.support_ma10:
            score += 5
            reasons.append("✅ MA10支撑有效")

        # === MACD 评分（15分）===
        macd_scores = {
            MACDStatus.GOLDEN_CROSS_ZERO: 15,  # 零轴上金叉最强
            MACDStatus.GOLDEN_CROSS: 12,      # 金叉
            MACDStatus.CROSSING_UP: 10,       # 上穿零轴
            MACDStatus.BULLISH: 8,            # 多头
            MACDStatus.BEARISH: 2,            # 空头
            MACDStatus.CROSSING_DOWN: 0,       # 下穿零轴
            MACDStatus.DEATH_CROSS: 0,        # 死叉
        }
        macd_score = macd_scores.get(result.macd_status, 5)
        score += macd_score

        if result.macd_status in [MACDStatus.GOLDEN_CROSS_ZERO, MACDStatus.GOLDEN_CROSS]:
            reasons.append(f"✅ {result.macd_signal}")
        elif result.macd_status in [MACDStatus.DEATH_CROSS, MACDStatus.CROSSING_DOWN]:
            risks.append(f"⚠️ {result.macd_signal}")
        else:
            reasons.append(result.macd_signal)

        # === RSI 评分（10分）===
        rsi_scores = {
            RSIStatus.OVERSOLD: 10,       # 超卖最佳
            RSIStatus.STRONG_BUY: 8,     # 强势
            RSIStatus.NEUTRAL: 5,        # 中性
            RSIStatus.WEAK: 3,            # 弱势
            RSIStatus.OVERBOUGHT: 0,       # 超买最差
        }
        rsi_score = rsi_scores.get(result.rsi_status, 5)
        score += rsi_score

        if result.rsi_status in [RSIStatus.OVERSOLD, RSIStatus.STRONG_BUY]:
            reasons.append(f"✅ {result.rsi_signal}")
        elif result.rsi_status == RSIStatus.OVERBOUGHT:
            risks.append(f"⚠️ {result.rsi_signal}")
        else:
            reasons.append(result.rsi_signal)

        # === 多因子加减分与风控收敛 (OHLCV 资金 / 周线 / ADX / 布林收敛 / 相对强弱) ===
        if result.ohlcv_flow_bias == "inflow":
            score += 5
            reasons.append(
                f"✅ {result.ohlcv_flow_label} (CMF20={result.cmf_20:+.2f}, MFI={result.mfi_14 or '-'})"
            )
        elif result.ohlcv_flow_bias == "outflow":
            score -= 5
            risks.append(
                f"⚠️ {result.ohlcv_flow_label} (CMF20={result.cmf_20:+.2f}, MFI={result.mfi_14 or '-'})"
            )

        if result.weekly_trend == "BULLISH":
            score += 5
            reasons.append("✅ 周线级别多头共振")
        elif result.weekly_trend == "BEARISH":
            score -= 5
            risks.append("⚠️ 周线级别偏空，谨慎逆势做多")

        if result.adx_14 is not None:
            if result.adx_14 >= 25.0 and (result.plus_di_14 or 0.0) > (result.minus_di_14 or 0.0):
                score += 4
                reasons.append(f"✅ ADX(14)={result.adx_14:.1f} 趋势强劲 (+DI>{result.minus_di_14:.1f})")
            elif result.adx_14 >= 25.0 and (result.minus_di_14 or 0.0) > (result.plus_di_14 or 0.0):
                score -= 4
                risks.append(f"⚠️ ADX(14)={result.adx_14:.1f} 空头趋势强劲 (-DI>{result.plus_di_14:.1f})")
            elif result.adx_14 < 20.0:
                score -= 4
                risks.append(f"⚠️ ADX(14)={result.adx_14:.1f}<20，无明显趋势（震荡防假突破）")

        if result.bb_squeeze and (result.bb_pct_b or 0.5) >= 0.5:
            reasons.append(
                f"⚡ 布林带波动率收敛蓄势 (带宽 {result.bb_bandwidth_pct:.1f}%, %B={result.bb_pct_b:.2f})"
            )

        rs_metric = (
            ("12-1M", result.rs_12_1_diff)
            if result.rs_12_1_diff is not None
            else (("6M", result.rs_126d_diff) if result.rs_126d_diff is not None else ("20D", result.rs_20d_diff))
        )
        if rs_metric[1] is not None and result.benchmark_code:
            if result.relative_strength_label == "OUTPERFORM":
                score += 4
                reasons.append(
                    f"✅ {rs_metric[0]}相对强弱跑赢基准 {result.benchmark_code} ({rs_metric[1]:+.2f}%)"
                )
            elif result.relative_strength_label == "UNDERPERFORM":
                score -= 4
                risks.append(
                    f"⚠️ {rs_metric[0]}相对强弱跑输基准 {result.benchmark_code} ({rs_metric[1]:+.2f}%)"
                )

        if result.above_ma200 is True:
            score += 3
            reasons.append(f"✅ 处于SMA200长期多头区间上方 (乖离 {result.bias_ma200:+.1f}%)")
        elif result.above_ma200 is False:
            score -= 3
            risks.append(f"⚠️ 位于SMA200长期均线下方 (乖离 {result.bias_ma200:+.1f}%)")

        if result.benchmark_above_ma200 is False:
            risks.append(f"⚠️ 市场基准 {result.benchmark_code} 位于SMA200下方（系统性风险体制，降低仓位）")

        if result.atr_14 is not None and result.suggested_stop_loss is not None:
            ch_str = f" / 移动止损 {result.chandelier_stop:.2f}" if result.chandelier_stop else ""
            reasons.append(
                f"📐 ATR(14)波动风控: 建议止损 {result.suggested_stop_loss:.2f}{ch_str} / 2:1目标 {result.suggested_take_profit:.2f} (ATR={result.atr_pct:.2f}%)"
            )

        score = max(0, min(100, int(round(score))))

        # === 综合判断 ===
        result.signal_score = score
        result.signal_reasons = reasons
        result.risk_factors = risks

        # 生成买入信号（与 canonical decision scale 保持一致）
        score_signal = signal_key_for_score(score)
        if score_signal == "strong_buy" and result.trend_status in [TrendStatus.STRONG_BULL, TrendStatus.BULL]:
            result.buy_signal = BuySignal.STRONG_BUY
        elif score_signal in {"strong_buy", "buy"} and result.trend_status in [
            TrendStatus.STRONG_BULL,
            TrendStatus.BULL,
            TrendStatus.WEAK_BULL,
        ]:
            result.buy_signal = BuySignal.BUY
        elif score_signal in {"strong_buy", "buy"} and result.trend_status in [
            TrendStatus.CONSOLIDATION,
            TrendStatus.WEAK_BEAR,
        ]:
            result.buy_signal = BuySignal.WAIT
        elif score_signal == "watch":
            result.buy_signal = BuySignal.WAIT
        elif score_signal == "sell" or result.trend_status in [TrendStatus.BEAR, TrendStatus.STRONG_BEAR]:
            result.buy_signal = BuySignal.STRONG_SELL
        else:
            result.buy_signal = BuySignal.SELL
    
    def format_analysis(self, result: TrendAnalysisResult) -> str:
        """
        格式化分析结果为文本

        Args:
            result: 分析结果

        Returns:
            格式化的分析文本
        """
        lines = [
            f"=== {result.code} 趋势分析 ===",
            f"",
            f"📊 趋势判断: {result.trend_status.value}",
            f"   均线排列: {result.ma_alignment}",
            f"   趋势强度: {result.trend_strength}/100",
            f"",
            f"📈 均线数据:",
            f"   现价: {result.current_price:.2f}",
            f"   MA5:  {result.ma5:.2f} (乖离 {result.bias_ma5:+.2f}%)",
            f"   MA10: {result.ma10:.2f} (乖离 {result.bias_ma10:+.2f}%)",
            f"   MA20: {result.ma20:.2f} (乖离 {result.bias_ma20:+.2f}%)",
            f"",
            f"📊 量能分析: {result.volume_status.value}",
            f"   量比(vs5日): {result.volume_ratio_5d:.2f}",
            f"   量能趋势: {result.volume_trend}",
            f"",
            f"📈 MACD指标: {result.macd_status.value}",
            f"   DIF: {result.macd_dif:.4f}",
            f"   DEA: {result.macd_dea:.4f}",
            f"   MACD: {result.macd_bar:.4f}",
            f"   信号: {result.macd_signal}",
            f"",
            f"📊 RSI指标: {result.rsi_status.value}",
            f"   RSI(6): {result.rsi_6:.1f}",
            f"   RSI(12): {result.rsi_12:.1f}",
            f"   RSI(24): {result.rsi_24:.1f}",
            f"   信号: {result.rsi_signal}",
        ]
        if result.ohlcv_flow_bias != "unavailable" or result.atr_14 is not None:
            lines.append("")
            lines.append("🔬 扩展量化指标:")
            if result.ohlcv_flow_bias != "unavailable":
                lines.append(
                    f"   量价资金代理: {result.ohlcv_flow_bias} (CMF20={result.cmf_20}, MFI14={result.mfi_14}, OBV5D={result.obv_delta_5d})"
                )
            if result.atr_14 is not None:
                lines.append(
                    f"   ATR(14): {result.atr_14:.4f} ({result.atr_pct:.2f}%) | 止损={result.suggested_stop_loss} | 目标={result.suggested_take_profit}"
                )
            if result.adx_14 is not None:
                lines.append(
                    f"   ADX(14): {result.adx_14:.1f} (+DI={result.plus_di_14:.1f}, -DI={result.minus_di_14:.1f})"
                )
            if result.bb_bandwidth_pct is not None:
                lines.append(
                    f"   布林带(20,2): 带宽={result.bb_bandwidth_pct:.2f}%, %B={result.bb_pct_b}, 收敛={result.bb_squeeze}"
                )
            if result.weekly_trend != "UNKNOWN":
                lines.append(f"   周线共振: {result.weekly_trend}")
            if result.ma200 is not None:
                lines.append(
                    f"   SMA200: {result.ma200:.2f} (上方={result.above_ma200}, 乖离={result.bias_ma200:+.2f}%)"
                )
            if (result.rs_12_1_diff is not None or result.rs_20d_diff is not None) and result.benchmark_code:
                lines.append(
                    f"   相对强弱({result.benchmark_code}): 12-1M={result.rs_12_1_diff}, 6M={result.rs_126d_diff}, 20D={result.rs_20d_diff} ({result.relative_strength_label})"
                )
        lines.extend([
            f"",
            f"🎯 操作建议: {result.buy_signal.value}",
            f"   综合评分: {result.signal_score}/100",
        ])

        if result.signal_reasons:
            lines.append(f"")
            lines.append(f"✅ 买入理由:")
            for reason in result.signal_reasons:
                lines.append(f"   {reason}")

        if result.risk_factors:
            lines.append(f"")
            lines.append(f"⚠️ 风险因素:")
            for risk in result.risk_factors:
                lines.append(f"   {risk}")

        return "\n".join(lines)


def analyze_stock(df: pd.DataFrame, code: str) -> TrendAnalysisResult:
    """
    便捷函数：分析单只股票
    
    Args:
        df: 包含 OHLCV 数据的 DataFrame
        code: 股票代码
        
    Returns:
        TrendAnalysisResult 分析结果
    """
    analyzer = StockTrendAnalyzer()
    return analyzer.analyze(df, code)


if __name__ == "__main__":
    # 测试代码
    logging.basicConfig(level=logging.INFO)
    
    # 模拟数据测试
    import numpy as np
    
    dates = pd.date_range(start='2025-01-01', periods=60, freq='D')
    np.random.seed(42)
    
    # 模拟多头排列的数据
    base_price = 10.0
    prices = [base_price]
    for i in range(59):
        change = np.random.randn() * 0.02 + 0.003  # 轻微上涨趋势
        prices.append(prices[-1] * (1 + change))
    
    df = pd.DataFrame({
        'date': dates,
        'open': prices,
        'high': [p * (1 + np.random.uniform(0, 0.02)) for p in prices],
        'low': [p * (1 - np.random.uniform(0, 0.02)) for p in prices],
        'close': prices,
        'volume': [np.random.randint(1000000, 5000000) for _ in prices],
    })
    
    analyzer = StockTrendAnalyzer()
    result = analyzer.analyze(df, '000001')
    print(analyzer.format_analysis(result))
