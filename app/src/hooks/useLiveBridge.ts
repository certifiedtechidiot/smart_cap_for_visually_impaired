import { useEffect, useRef, useState } from 'react';
import { parseTelemetry, type LiveReading } from '../lib/proximity';

export type BridgeStatus = 'idle' | 'connecting' | 'live';

interface LiveBridgeOptions {
  active: boolean;
  url: string;
  onReading: (reading: LiveReading) => void;
  onDisconnected: (reason: string) => void;
  onNotice: (message: string) => void;
}

/**
 * Optional smart-stick bridge client.
 * ws:// or wss:// uses WebSocket. http:// or https:// polls JSON every 500 ms.
 * On any connection failure it calls onDisconnected so the parent can return to the simulator.
 */
export function useLiveBridge({
  active,
  url,
  onReading,
  onDisconnected,
  onNotice,
}: LiveBridgeOptions): BridgeStatus {
  const [status, setStatus] = useState<BridgeStatus>('idle');
  const callbacksRef = useRef({ onReading, onDisconnected, onNotice });

  useEffect(() => {
    callbacksRef.current = { onReading, onDisconnected, onNotice };
  }, [onReading, onDisconnected, onNotice]);

  useEffect(() => {
    if (!active) {
      setStatus('idle');
      return;
    }

    let cancelled = false;
    let handled = false;
    let timer: number | undefined;
    let socket: WebSocket | null = null;
    let activeAbort: AbortController | null = null;

    const fail = (reason: string) => {
      if (cancelled || handled) return;
      handled = true;
      setStatus('idle');
      callbacksRef.current.onDisconnected(reason);
    };

    const accept = (raw: unknown) => {
      const reading = parseTelemetry(raw);
      if (!reading) {
        callbacksRef.current.onNotice('The live bridge sent a reading in an unknown format. Waiting for the next one.');
        return;
      }
      setStatus('live');
      callbacksRef.current.onReading(reading);
    };

    let parsed: URL;
    try {
      parsed = new URL(url);
    } catch {
      fail('The bridge address is not valid. Simulator is active again.');
      return;
    }

    setStatus('connecting');

    if (parsed.protocol === 'ws:' || parsed.protocol === 'wss:') {
      try {
        socket = new WebSocket(parsed.toString());
      } catch {
        fail('The browser could not open the live bridge connection. Simulator is active again.');
        return;
      }

      socket.onmessage = (event) => {
        if (cancelled) return;
        try {
          accept(JSON.parse(String(event.data)));
        } catch {
          callbacksRef.current.onNotice('The live bridge sent data that was not JSON. Waiting for the next reading.');
        }
      };
      socket.onerror = () => fail('Could not reach the live bridge. Simulator is active again.');
      socket.onclose = () => fail('The live bridge disconnected. Simulator is active again.');
    } else if (parsed.protocol === 'http:' || parsed.protocol === 'https:') {
      const poll = async () => {
        if (cancelled || handled) return;
        const controller = new AbortController();
        activeAbort = controller;
        const timeout = window.setTimeout(() => controller.abort(), 3500);
        try {
          const response = await fetch(parsed.toString(), {
            cache: 'no-store',
            headers: { Accept: 'application/json' },
            signal: controller.signal,
          });
          window.clearTimeout(timeout);
          if (!response.ok) {
            fail(`The live bridge answered with status ${response.status}. Simulator is active again.`);
            return;
          }
          const raw: unknown = await response.json();
          if (cancelled || handled) return;
          accept(raw);
        } catch {
          window.clearTimeout(timeout);
          fail('Could not reach the live bridge. Simulator is active again.');
          return;
        }
        if (!cancelled && !handled) {
          timer = window.setTimeout(() => {
            void poll();
          }, 500);
        }
      };
      void poll();
    } else {
      fail('Use a ws://, wss://, http://, or https:// bridge address. Simulator is active again.');
      return;
    }

    return () => {
      cancelled = true;
      if (timer !== undefined) window.clearTimeout(timer);
      activeAbort?.abort();
      if (socket) {
        socket.onopen = null;
        socket.onmessage = null;
        socket.onerror = null;
        socket.onclose = null;
        socket.close();
      }
    };
  }, [active, url]);

  return status;
}
