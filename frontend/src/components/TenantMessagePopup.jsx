import React, { useEffect, useRef, useState, useCallback } from 'react';
import { api, useAuth } from '../App';
import { Megaphone, X } from 'lucide-react';

// Mesazhi/top-up i caktuar nga super admin. Shfaqet kur hapet paneli i firmes dhe arka POS.
// Perdoruesi (admin, menaxher, arketar) mund ta largoje; rishfaqet pas intervalit te caktuar.
const MAX_TIMER_MS = 2 ** 31 - 1;
const POLL_MS = 5 * 60 * 1000;

const TenantMessagePopup = () => {
  const { user } = useAuth();
  const [message, setMessage] = useState(null);
  const timer = useRef(null);
  const active = !!user && user.role !== 'super_admin';

  const load = useCallback(async () => {
    try {
      const { data } = await api.get('/tenants/my-message');
      clearTimeout(timer.current);
      if (data.show && data.message) {
        setMessage(data.message);
      } else {
        setMessage(null);
        if (data.next_in_seconds) {
          // Rishfaqja ne kohen e caktuar, edhe nese faqja mbetet e hapur
          timer.current = setTimeout(load, Math.min(data.next_in_seconds * 1000 + 1000, MAX_TIMER_MS));
        }
      }
    } catch {
      /* mesazhi nuk duhet te nderpreje punen e firmes */
    }
  }, []);

  useEffect(() => {
    if (!active) return undefined;
    load();
    const poll = setInterval(load, POLL_MS);
    const onVisible = () => { if (document.visibilityState === 'visible') load(); };
    document.addEventListener('visibilitychange', onVisible);
    return () => {
      clearInterval(poll);
      clearTimeout(timer.current);
      document.removeEventListener('visibilitychange', onVisible);
    };
  }, [active, load]);

  const dismiss = async () => {
    const current = message;
    setMessage(null);
    if (!current) return;
    try {
      await api.post('/tenants/my-message/dismiss', { message_id: current.id });
    } catch {
      /* ne rast gabimi rishfaqet ne rifreskimin e radhes */
    }
    load();
  };

  if (!active || !message) return null;

  return (
    <div className="fixed inset-0 z-[100] flex items-center justify-center bg-black/50 p-4" role="dialog" aria-modal="true" aria-label={message.title || 'Njoftim'}>
      <div className="w-full max-w-md rounded-2xl bg-white shadow-2xl overflow-hidden">
        <div className="flex items-center justify-between bg-gradient-to-br from-[#0E4B49] to-[#009891] px-5 py-4 text-white">
          <div className="flex items-center gap-2 font-semibold">
            <Megaphone className="h-5 w-5" />
            <span>{message.title || 'Njoftim'}</span>
          </div>
          <button type="button" onClick={dismiss} aria-label="Largo" className="rounded-full p-1 hover:bg-white/20">
            <X className="h-5 w-5" />
          </button>
        </div>
        <div className="px-5 py-5 text-gray-800 whitespace-pre-wrap break-words">{message.text}</div>
        <div className="flex items-center justify-between gap-3 border-t px-5 py-3 bg-gray-50">
          <span className="text-xs text-gray-500">Do të shfaqet përsëri pas {message.interval_hours} {message.interval_hours === 1 ? 'ore' : 'orësh'}</span>
          <button type="button" onClick={dismiss} className="rounded-lg bg-[#0E4B49] px-4 py-2 text-sm font-medium text-white hover:bg-[#0A3634]">
            Largo
          </button>
        </div>
      </div>
    </div>
  );
};

export default TenantMessagePopup;
