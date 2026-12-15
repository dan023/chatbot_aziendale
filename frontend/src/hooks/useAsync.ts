import { useCallback, useEffect, useRef, useState } from "react";

export interface AsyncState<T> {
  data: T | undefined;
  error: unknown;
  loading: boolean;
  /** `silent`: aggiorna senza mostrare il caricamento (polling). */
  reload: (silent?: boolean) => void;
  setData: (data: T) => void;
}

/**
 * Carica dati all'avvio e quando cambiano le dipendenze (FR-UI-005: caricamento, errore, dati).
 * Le risposte arrivate fuori ordine vengono ignorate.
 */
export function useAsync<T>(load: () => Promise<T>, deps: readonly unknown[]): AsyncState<T> {
  const [data, setData] = useState<T>();
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);
  const latest = useRef(0);
  const silentNext = useRef(false);

  useEffect(() => {
    const id = ++latest.current;
    if (!silentNext.current) setLoading(true);
    silentNext.current = false;
    load().then(
      (result) => {
        if (id !== latest.current) return;
        setData(result);
        setError(null);
        setLoading(false);
      },
      (err: unknown) => {
        if (id !== latest.current) return;
        setError(err);
        setLoading(false);
      },
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);

  const reload = useCallback((silent = false) => {
    silentNext.current = silent;
    setTick((n) => n + 1);
  }, []);
  return { data, error, loading, reload, setData };
}

/** Esegue `callback` ogni `ms` millisecondi finché `active` è vero (stato dei documenti). */
export function useInterval(callback: () => void, ms: number, active: boolean) {
  const saved = useRef(callback);
  useEffect(() => {
    saved.current = callback;
  });
  useEffect(() => {
    if (!active) return;
    const id = setInterval(() => saved.current(), ms);
    return () => clearInterval(id);
  }, [ms, active]);
}

/** Valore che si aggiorna solo dopo `ms` senza modifiche (ricerca mentre si digita). */
export function useDebounced<T>(value: T, ms: number): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const id = setTimeout(() => setDebounced(value), ms);
    return () => clearTimeout(id);
  }, [value, ms]);
  return debounced;
}
