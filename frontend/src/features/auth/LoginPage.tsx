import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Layers, Lock, Mail, ArrowRight } from 'lucide-react';
import { authService, formatApiError } from '../../services/api';
import { useAuthStore } from '../../stores/useAuthStore';

export const LoginPage: React.FC = () => {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const { login } = useAuthStore();
  const navigate = useNavigate();

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);

    try {
      const normalizedEmail = email.trim().toLowerCase();
      const data = await authService.login(normalizedEmail, password);

      login(data.access_token, {
        id: data.user_id,
        nombre: data.nombre,
        email: normalizedEmail,
        rol: data.rol,
        activo: true,
      });
      navigate('/');
    } catch (err: unknown) {
      setError(formatApiError(err, 'No se pudo iniciar sesión. Verifique sus credenciales.'));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#0A0A0C] flex items-center justify-center p-4 selection:bg-[#FF4A15] selection:text-white">
      <div className="bg-[#141416] rounded-card border border-white/[0.08] max-w-[440px] w-full p-8 sm:p-10 relative">
        <div className="text-center mb-8">
          <div className="w-12 h-12 bg-[#34D399] rounded-2xl flex items-center justify-center mx-auto mb-4 text-black">
            <Layers className="w-6 h-6" />
          </div>
          <h2 className="text-2xl font-extrabold text-white tracking-tight font-sans">
            BuenVecino POS
          </h2>
          <p className="text-xs text-[#8E8E93] mt-1 font-medium">
            Acceso autorizado para personal registrado
          </p>
        </div>

        {error && (
          <div
            role="alert"
            className="mb-6 p-3 bg-[#FF4D6A]/15 border border-[#FF4D6A]/30 rounded-2xl text-[#FF4D6A] text-xs text-center font-bold"
          >
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="text-xs font-bold text-[#8E8E93] uppercase tracking-wider mb-1.5 block">
              Correo Electrónico
            </label>
            <div className="relative">
              <Mail className="w-4 h-4 text-[#8E8E93] absolute left-4 top-4 pointer-events-none" />
              <input
                type="email"
                required
                autoComplete="username"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="usuario@dominio.com"
                className="w-full h-12 pl-11 pr-4 bg-[#1C1C1F] border border-white/[0.08] rounded-full text-xs text-white placeholder-[#5C5C62] focus:outline-none focus:border-white/30"
              />
            </div>
          </div>

          <div>
            <label className="text-xs font-bold text-[#8E8E93] uppercase tracking-wider mb-1.5 block">
              Contraseña
            </label>
            <div className="relative">
              <Lock className="w-4 h-4 text-[#8E8E93] absolute left-4 top-4 pointer-events-none" />
              <input
                type="password"
                required
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••••••"
                className="w-full h-12 pl-11 pr-4 bg-[#1C1C1F] border border-white/[0.08] rounded-full text-xs text-white placeholder-[#5C5C62] focus:outline-none focus:border-white/30"
              />
            </div>
          </div>

          <button
            type="submit"
            disabled={loading}
            className="w-full h-14 bg-white hover:bg-neutral-200 text-black font-extrabold text-sm rounded-full transition-colors flex items-center justify-center gap-2 cursor-pointer mt-2 disabled:opacity-50"
          >
            <span>{loading ? 'Verificando...' : 'Iniciar Sesión'}</span>
            <ArrowRight className="w-4 h-4 stroke-[3]" />
          </button>
        </form>

        <p className="mt-6 pt-5 border-t border-white/[0.06] text-[11px] text-[#8E8E93] text-center leading-relaxed">
          Las cuentas de caja y administración son gestionadas internamente por el administrador del establecimiento.
        </p>
      </div>
    </div>
  );
};
