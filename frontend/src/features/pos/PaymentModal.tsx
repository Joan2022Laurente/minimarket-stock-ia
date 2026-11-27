import React, { useState, useEffect, useRef } from 'react';
import axios from 'axios';
import { DollarSign, Smartphone, CreditCard, X, Printer, CheckCircle2, CloudUpload, AlertTriangle } from 'lucide-react';
import { formatApiError, ventaService } from '../../services/api';
import { useCartStore } from '../../stores/useCartStore';
import { VentaResponse } from '../../types/venta';

interface PaymentModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSaleSuccess?: () => void;
}

function generateIdempotencyKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return `pos-${Date.now()}-${Math.random().toString(36).slice(2, 12)}`;
}

export const PaymentModal: React.FC<PaymentModalProps> = ({ isOpen, onClose, onSaleSuccess }) => {
  const { items, getTotal, clearCart } = useCartStore();
  const [metodo, setMetodo] = useState<'efectivo' | 'yape_plin' | 'tarjeta'>('efectivo');
  const [montoPagado, setMontoPagado] = useState<number>(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [uncertainCommit, setUncertainCommit] = useState(false);
  const [ticketVenta, setTicketVenta] = useState<VentaResponse | null>(null);
  const [ticketItems, setTicketItems] = useState<{ nombre: string; cantidad: number; subtotal: number }[]>([]);
  const [s3Status, setS3Status] = useState<string | null>(null);
  const [backingUpS3, setBackingUpS3] = useState(false);

  // Clave estable para este intento de carrito: evita duplicar cobros ante reconexión o estado incierto
  const idempotencyRef = useRef<string | null>(null);
  const cartFingerprint = items.map((i) => `${i.producto.id}:${i.cantidad}`).join('|');
  const prevFingerprintRef = useRef<string>('');

  const total = getTotal();

  useEffect(() => {
    if (cartFingerprint !== prevFingerprintRef.current) {
      prevFingerprintRef.current = cartFingerprint;
      idempotencyRef.current = cartFingerprint ? generateIdempotencyKey() : null;
      setUncertainCommit(false);
    }
  }, [cartFingerprint]);

  useEffect(() => {
    if (isOpen && !ticketVenta) {
      setMetodo('efectivo');
      setMontoPagado(total);
      setError(null);
      setS3Status(null);
      if (!idempotencyRef.current && items.length > 0) {
        idempotencyRef.current = generateIdempotencyKey();
      }
    }
  }, [isOpen, total, ticketVenta, items.length]);

  if (!isOpen) return null;

  const vuelto = metodo === 'efectivo' ? Math.max(0, Number((montoPagado - total).toFixed(2))) : 0;
  const saldoInsuficiente = metodo === 'efectivo' && montoPagado < total;

  const handleCobrar = async () => {
    setError(null);
    if (metodo === 'efectivo' && montoPagado < total) {
      setError('El monto pagado en efectivo no puede ser menor al total.');
      return;
    }

    const idemKey = idempotencyRef.current || generateIdempotencyKey();
    idempotencyRef.current = idemKey;

    setLoading(true);
    try {
      const itemsPayload = items.map((i) => ({
        producto_id: i.producto.id,
        cantidad: i.cantidad,
      }));

      const cachedTicketItems = items.map((i) => ({
        nombre: i.producto.nombre,
        cantidad: i.cantidad,
        subtotal: i.subtotal,
      }));

      const payload = {
        metodo_pago: metodo,
        monto_pagado: metodo === 'efectivo' ? montoPagado : total,
        items: itemsPayload,
      };

      // Sin reintentos automáticos: ante fallo recuperable se preserva el carrito y su clave idempotente
      const res = await ventaService.checkout(payload, idemKey);
      setTicketItems(cachedTicketItems);
      setTicketVenta(res);
      setUncertainCommit(false);
      idempotencyRef.current = null;
      clearCart();
      onSaleSuccess?.();
    } catch (err: unknown) {
      if (axios.isAxiosError(err) && (!err.response || err.response.data?.code === 'COMMIT_UNCERTAIN')) {
        setUncertainCommit(true);
      }
      setError(formatApiError(err, 'Error al procesar la venta en caja.'));
    } finally {
      setLoading(false);
    }
  };

  const handleBackupS3 = async () => {
    if (!ticketVenta) return;
    setBackingUpS3(true);
    try {
      const res = await ventaService.backupReceiptS3(ticketVenta.venta_id);
      setS3Status(`Comprobante almacenado (${res.storage}): ${res.s3_key}`);
    } catch (err: unknown) {
      setS3Status(formatApiError(err, 'No se pudo respaldar el comprobante (la venta ya está confirmada).'));
    } finally {
      setBackingUpS3(false);
    }
  };

  const handleCerrarTodo = () => {
    setTicketVenta(null);
    setS3Status(null);
    onClose();
  };

  const quickBills = [10, 20, 50, 100, 200];

  return (
    <div className="fixed inset-0 bg-black/80 flex items-center justify-center p-4 z-50">
      <div className="bg-[#141416] rounded-card border border-white/[0.12] max-w-lg w-full p-7 animate-pop text-white">
        <div className="flex justify-between items-center pb-4 border-b border-white/[0.08] mb-5">
          <div>
            <h3 className="font-extrabold text-lg tracking-tight text-white">
              {ticketVenta ? 'Venta Completada' : 'Finalizar Venta'}
            </h3>
            <p className="text-xs text-[#8E8E93] mt-0.5">
              {ticketVenta
                ? 'Comprobante emitido exitosamente'
                : 'Seleccione el método de pago y registre el cobro'}
            </p>
          </div>
          <button
            onClick={handleCerrarTodo}
            className="w-9 h-9 rounded-full bg-[#1C1C1F] border border-white/[0.08] flex items-center justify-center text-[#8E8E93] hover:text-white transition"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {error && (
          <div className="mb-4 p-3 bg-[#FF4D6A]/15 border border-[#FF4D6A]/30 rounded-xl text-[#FF4D6A] text-xs font-semibold">
            {error}
          </div>
        )}

        {uncertainCommit && !ticketVenta && (
          <div className="mb-4 p-3 bg-[#FFD21F]/15 border border-[#FFD21F]/30 rounded-xl text-[#FFD21F] text-xs leading-relaxed flex items-start gap-2">
            <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
            <span>
              Estado de conexión incierto: revise primero la pestaña <strong>Ventas</strong> para verificar si el ticket fue emitido. Su carrito sigue intacto y protegido contra cobro duplicado.
            </span>
          </div>
        )}

        {!ticketVenta ? (
          <div className="space-y-5">
            <div className="grid grid-cols-3 gap-2.5">
              <button
                type="button"
                onClick={() => {
                  setMetodo('efectivo');
                  setMontoPagado(total);
                }}
                className={`h-14 rounded-tile font-bold text-xs flex flex-col items-center justify-center gap-1.5 transition-colors ${
                  metodo === 'efectivo'
                    ? 'bg-white text-black'
                    : 'bg-[#1C1C1F] text-[#8E8E93] border border-white/[0.06] hover:text-white'
                }`}
              >
                <DollarSign className="w-4 h-4" />
                <span>Efectivo</span>
              </button>

              <button
                type="button"
                onClick={() => setMetodo('yape_plin')}
                className={`h-14 rounded-tile font-bold text-xs flex flex-col items-center justify-center gap-1.5 transition-colors ${
                  metodo === 'yape_plin'
                    ? 'bg-white text-black'
                    : 'bg-[#1C1C1F] text-[#8E8E93] border border-white/[0.06] hover:text-white'
                }`}
              >
                <Smartphone className="w-4 h-4" />
                <span>Yape / Plin</span>
              </button>

              <button
                type="button"
                onClick={() => setMetodo('tarjeta')}
                className={`h-14 rounded-tile font-bold text-xs flex flex-col items-center justify-center gap-1.5 transition-colors ${
                  metodo === 'tarjeta'
                    ? 'bg-white text-black'
                    : 'bg-[#1C1C1F] text-[#8E8E93] border border-white/[0.06] hover:text-white'
                }`}
              >
                <CreditCard className="w-4 h-4" />
                <span>Tarjeta</span>
              </button>
            </div>

            <div className="bg-[#1C1C1F] rounded-tile border border-white/[0.06] text-center py-5">
              <span className="text-xs font-semibold text-[#8E8E93] uppercase tracking-wider">
                Total a Pagar
              </span>
              <div className="text-4xl font-extrabold text-white font-sans mt-1">
                S/ {total.toFixed(2)}
              </div>
            </div>

            {metodo === 'efectivo' && (
              <div className="space-y-3">
                <div>
                  <label className="text-xs font-semibold text-[#8E8E93] mb-1.5 block">
                    Monto Recibido (S/)
                  </label>
                  <input
                    type="number"
                    step="0.10"
                    min="0"
                    value={montoPagado || ''}
                    onChange={(e) => setMontoPagado(Number(e.target.value))}
                    className="w-full h-12 bg-[#1C1C1F] border border-white/[0.1] rounded-full text-center text-xl font-extrabold font-mono text-white focus:outline-none focus:border-[#FF4A15]"
                  />
                </div>

                <div className="flex gap-1.5 justify-center flex-wrap">
                  {quickBills.map((b) => (
                    <button
                      key={b}
                      type="button"
                      onClick={() => setMontoPagado(b)}
                      className="px-3.5 py-1.5 rounded-full bg-[#1C1C1F] border border-white/[0.08] text-xs font-mono font-bold text-white hover:border-white/30"
                    >
                      S/ {b}
                    </button>
                  ))}
                  <button
                    type="button"
                    onClick={() => setMontoPagado(total)}
                    className="px-3.5 py-1.5 rounded-full bg-[#FF4A15]/20 border border-[#FF4A15]/40 text-xs font-bold text-[#FF4A15]"
                  >
                    Exacto
                  </button>
                </div>

                <div className="flex justify-between items-center p-3.5 rounded-tile bg-[#1C1C1F] border border-white/[0.06]">
                  <span className="text-xs text-[#8E8E93] font-semibold">
                    {saldoInsuficiente ? 'Faltante:' : 'Vuelto a Entregar:'}
                  </span>
                  <span
                    className={`px-3 py-1 rounded-full text-sm font-extrabold font-mono ${
                      saldoInsuficiente
                        ? 'bg-[#FF4D6A]/20 text-[#FF4D6A]'
                        : 'bg-[#34D399] text-black'
                    }`}
                  >
                    S/ {saldoInsuficiente ? (total - montoPagado).toFixed(2) : vuelto.toFixed(2)}
                  </span>
                </div>
              </div>
            )}

            <div className="flex gap-3 pt-2">
              <button
                type="button"
                onClick={onClose}
                className="flex-1 h-12 rounded-full bg-[#1C1C1F] border border-white/[0.08] text-xs font-bold text-[#8E8E93] hover:text-white"
              >
                Cancelar
              </button>
              <button
                type="button"
                disabled={loading || saldoInsuficiente}
                onClick={handleCobrar}
                className="flex-2 h-12 rounded-full bg-[#FF4A15] hover:bg-[#E63900] text-white text-xs font-extrabold disabled:opacity-40"
              >
                {loading ? 'Procesando Venta...' : 'Confirmar Cobro'}
              </button>
            </div>
          </div>
        ) : (
          <div className="space-y-4">
            <div className="p-4 rounded-tile bg-[#34D399]/15 border border-[#34D399]/30 flex items-center gap-3">
              <div className="w-10 h-10 rounded-full bg-[#34D399] text-black flex items-center justify-center shrink-0">
                <CheckCircle2 className="w-6 h-6" />
              </div>
              <div>
                <p className="font-extrabold text-sm text-[#34D399]">
                  ¡Venta realizada con éxito!
                </p>
                <p className="text-[11px] text-[#8E8E93] mt-0.5">
                  Ticket {ticketVenta.numero_ticket} · Stock actualizado atómicamente
                </p>
              </div>
            </div>

            <div className="bg-white text-slate-900 rounded-tile p-5 font-mono text-xs space-y-2">
              <div className="text-center border-b border-slate-300 pb-2">
                <h4 className="font-extrabold text-sm text-slate-900">MINIMARKET EL BUEN VECINO</h4>
                <p className="text-[10px] text-slate-500">BOLETA ELECTRÓNICA: {ticketVenta.numero_ticket}</p>
              </div>

              <div className="space-y-1 py-2 border-b border-slate-300 text-[11px]">
                {ticketItems.map((it, idx) => (
                  <div key={idx} className="flex justify-between">
                    <span className="truncate max-w-[180px]">
                      {it.cantidad}x {it.nombre}
                    </span>
                    <span className="font-bold">S/ {Number(it.subtotal).toFixed(2)}</span>
                  </div>
                ))}
              </div>

              <div className="pt-1 space-y-0.5 text-xs">
                <div className="flex justify-between font-bold text-sm">
                  <span>TOTAL:</span>
                  <span>S/ {Number(ticketVenta.total).toFixed(2)}</span>
                </div>
                {Number(ticketVenta.vuelto ?? 0) > 0 && (
                  <div className="flex justify-between text-emerald-700 font-bold text-xs">
                    <span>VUELTO:</span>
                    <span>S/ {Number(ticketVenta.vuelto).toFixed(2)}</span>
                  </div>
                )}
              </div>
            </div>

            {s3Status && (
              <div className="p-2.5 rounded-xl bg-[#1C1C1F] border border-[#34D399]/30 text-[11px] text-[#34D399] font-mono text-center">
                {s3Status}
              </div>
            )}

            <div className="flex gap-2.5 pt-2">
              <button
                type="button"
                onClick={handleBackupS3}
                disabled={backingUpS3}
                className="h-12 px-4 rounded-full bg-[#1C1C1F] border border-white/[0.08] text-xs font-bold text-white flex items-center justify-center gap-1.5 hover:border-white/30 disabled:opacity-50"
              >
                <CloudUpload className="w-4 h-4 text-[#FF4A15]" />
                <span>{backingUpS3 ? 'Subiendo...' : 'S3'}</span>
              </button>
              <button
                type="button"
                onClick={() => window.print()}
                className="flex-1 h-12 rounded-full bg-[#1C1C1F] border border-white/[0.08] text-xs font-bold text-white flex items-center justify-center gap-2 hover:border-white/30"
              >
                <Printer className="w-4 h-4" />
                <span>Imprimir</span>
              </button>
              <button
                type="button"
                onClick={handleCerrarTodo}
                className="flex-1 h-12 rounded-full bg-white text-black text-xs font-extrabold hover:bg-neutral-200"
              >
                Nueva Venta
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
