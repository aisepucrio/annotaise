'use client';

import { useCallback, useEffect, useRef } from 'react';
import { toast } from 'sonner';

export type SaveReason = 'manual' | 'auto';

type UseAutoSaveOptions = {
  save: () => Promise<void>;
  canSave?: (reason: SaveReason) => boolean;
  getSuccessMessage: (reason: SaveReason) => string;
  getErrorMessage: (error: unknown) => string;
  intervalMs?: number;
};

const DEFAULT_INTERVAL_MS = 30000;

export function useAutoSave(options: UseAutoSaveOptions) {
  const optionsRef = useRef(options);
  const changesRef = useRef({ hasChanges: false, version: 0 });
  const pendingSaveRef = useRef<Promise<boolean> | null>(null);
  const lastAutoErrorRef = useRef<string | null>(null);

  useEffect(() => {
    optionsRef.current = options;
  });

  const markChanged = useCallback(() => {
    changesRef.current = { hasChanges: true, version: changesRef.current.version + 1 };
  }, []);

  const hasChanges = useCallback(() => changesRef.current.hasChanges, []);

  const save = useCallback(async (reason: SaveReason = 'manual'): Promise<boolean> => {
    if (reason === 'auto' && !changesRef.current.hasChanges) {
      return true;
    }

    const pendingSave = pendingSaveRef.current;
    if (pendingSave) {
      await pendingSave;
      if (reason === 'auto' && !changesRef.current.hasChanges) {
        return true;
      }
    }

    const { canSave, save: persist, getSuccessMessage, getErrorMessage } = optionsRef.current;
    if (canSave && !canSave(reason)) {
      return false;
    }

    const savedVersion = changesRef.current.version;

    const savePromise = (async () => {
      try {
        await persist();

        if (changesRef.current.version === savedVersion) {
          changesRef.current.hasChanges = false;
        }
        lastAutoErrorRef.current = null;
        toast.success(getSuccessMessage(reason));
        return true;
      } catch (error) {
        const message = getErrorMessage(error);
        if (reason === 'manual' || lastAutoErrorRef.current !== message) {
          toast.error(message);
        }
        if (reason === 'auto') {
          lastAutoErrorRef.current = message;
        }
        return false;
      }
    })();

    pendingSaveRef.current = savePromise;
    const didSave = await savePromise;
    if (pendingSaveRef.current === savePromise) {
      pendingSaveRef.current = null;
    }

    return didSave;
  }, []);

  useEffect(() => {
    const intervalId = window.setInterval(() => {
      if (changesRef.current.hasChanges) {
        void save('auto');
      }
    }, optionsRef.current.intervalMs ?? DEFAULT_INTERVAL_MS);

    return () => window.clearInterval(intervalId);
  }, [save]);

  useEffect(() => {
    return () => {
      if (changesRef.current.hasChanges) {
        void save('auto');
      }
    };
  }, [save]);

  return { save, markChanged, hasChanges };
}
