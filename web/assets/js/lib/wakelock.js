// Keep a kiosk screen awake. The browser releases the lock whenever the tab is hidden,
// so it is requested again each time the page becomes visible.

export function keepScreenAwake() {
  if (!('wakeLock' in navigator)) return () => {};
  let lock = null;
  let stopped = false;

  const acquire = async () => {
    if (stopped || document.visibilityState !== 'visible' || lock) return;
    try {
      lock = await navigator.wakeLock.request('screen');
      lock.addEventListener('release', () => { lock = null; }, { once: true });
    } catch {
      // Denied (battery saver, policy). The kiosk still works; the screen may dim.
    }
  };

  document.addEventListener('visibilitychange', acquire);
  acquire();
  return () => {
    stopped = true;
    document.removeEventListener('visibilitychange', acquire);
    lock?.release();
  };
}
