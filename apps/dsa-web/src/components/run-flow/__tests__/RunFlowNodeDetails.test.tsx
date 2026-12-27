import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { RunFlowNode } from '../../../types/runFlow';
import { RunFlowNodeDetails } from '../RunFlowNodeDetails';

describe('RunFlowNodeDetails', () => {
  it('hides provider metrics that do not apply to queue nodes', () => {
    const node: RunFlowNode = {
      id: 'task_queue',
      lane: 'entry',
      kind: 'queue',
      label: '任务队列',
      status: 'success',
      startedAt: '2026-06-08T22:14:25',
      message: '任务进入运行队列',
    };

    render(<RunFlowNodeDetails node={node} />);

    expect(screen.getByText('任务队列')).toBeInTheDocument();
    expect(screen.getByText('Tür')).toBeInTheDocument();
    expect(screen.getByText('Kuyruk')).toBeInTheDocument();
    expect(screen.getByText('Başladı')).toBeInTheDocument();
    expect(screen.queryByText('Sağlayıcı')).not.toBeInTheDocument();
    expect(screen.queryByText('Süre')).not.toBeInTheDocument();
    expect(screen.queryByText('Deneme')).not.toBeInTheDocument();
    expect(screen.queryByText('Kayıt')).not.toBeInTheDocument();
  });

  it('renders ContextPack quality metadata as structured details instead of raw JSON', () => {
    const node: RunFlowNode = {
      id: 'context_pack',
      lane: 'analysis',
      kind: 'analysis',
      label: 'ContextPack',
      status: 'degraded',
      metadata: {
        topologyGroup: 'context_pack',
        packVersion: '1.0',
        counts: {
          available: 4,
          missing: 1,
          partial: 1,
          fallback: 0,
        },
        dataQuality: {
          overallScore: 91,
          level: 'good',
          blockScores: {
            quote: 100,
            dailyBars: 100,
            technical: 100,
            news: 35,
          },
        },
        context_status_counts: {
          success: 4,
          degraded: 1,
          skipped: 1,
        },
      },
    };

    render(<RunFlowNodeDetails node={node} />);

    expect(screen.getByText('Bağlam kalitesi')).toBeInTheDocument();
    expect(screen.getByText('Genel puan')).toBeInTheDocument();
    expect(screen.getByText('91')).toBeInTheDocument();
    expect(screen.getByText('Bölüm puanları')).toBeInTheDocument();
    expect(screen.getByText('news')).toBeInTheDocument();
    expect(screen.getByText('35')).toBeInTheDocument();
    expect(screen.getByText('Sürüm')).toBeInTheDocument();
    expect(screen.getByText('1.0')).toBeInTheDocument();
    expect(screen.queryByText('Sağlayıcı')).not.toBeInTheDocument();
    expect(screen.queryByText('Süre')).not.toBeInTheDocument();
    expect(screen.queryByText('Deneme')).not.toBeInTheDocument();
    expect(screen.queryByText('Kayıt')).not.toBeInTheDocument();
    expect(screen.queryByText('counts')).not.toBeInTheDocument();
    expect(screen.queryByText('dataQuality')).not.toBeInTheDocument();
    expect(screen.queryByText('context_status_counts')).not.toBeInTheDocument();
    expect(screen.queryByText(/overallScore/)).not.toBeInTheDocument();
  });

  it('keeps provider metrics visible for data source nodes', () => {
    const node: RunFlowNode = {
      id: 'topology_data_realtime_quote',
      lane: 'data_source',
      kind: 'data_source',
      label: '实时行情',
      provider: 'TushareFetcher -> AkshareFetcher',
      status: 'fallback',
      durationMs: 750,
      attempts: 2,
      recordCount: 39,
    };

    render(<RunFlowNodeDetails node={node} />);

    expect(screen.getByText('Sağlayıcı')).toBeInTheDocument();
    expect(screen.getByText('TushareFetcher -> AkshareFetcher')).toBeInTheDocument();
    expect(screen.getByText('Süre')).toBeInTheDocument();
    expect(screen.getByText('750 ms')).toBeInTheDocument();
    expect(screen.getByText('Deneme')).toBeInTheDocument();
    expect(screen.getByText('2')).toBeInTheDocument();
    expect(screen.getByText('Kayıt')).toBeInTheDocument();
    expect(screen.getByText('39')).toBeInTheDocument();
  });
});
