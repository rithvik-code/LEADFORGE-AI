import { useCallback, useEffect, useRef, useState } from "react";

interface Particle {
  x: number;
  y: number;
  vx: number;
  vy: number;
  bx: number;
  by: number;
  size: number;
  color: string;
  angle: number;
  reach: number;
  phase: number;
  speed: number;
}

const PALETTE = ["#8b5cf6", "#a855f7", "#22d3ee", "#2dd4bf", "#c4b5fd"];

const NODES: Array<[number, number]> = [
  [0.2, 0.22],
  [0.72, 0.22],
  [0.5, 0.5],
  [0.8, 0.78],
  [0.24, 0.78],
];

const EDGES: Array<[number, number]> = [
  [0, 1],
  [1, 2],
  [2, 3],
  [2, 4],
  [4, 0],
];

function makeRandom(seed: number) {
  let value = seed >>> 0;
  return () => {
    value = (value * 1664525 + 1013904223) >>> 0;
    return value / 4294967296;
  };
}

function buildParticles(size: number, compact: boolean): Particle[] {
  const rand = makeRandom(20261217);
  const countScale = compact ? 0.62 : 1;
  const particles: Particle[] = [];
  const center = size / 2;

  const add = (nx: number, ny: number, sizeFactor: number, bias = 0) => {
    const x = nx * size;
    const y = ny * size;
    const dx = x - center;
    const dy = y - center;
    const angle = Math.atan2(dy, dx) + (rand() - 0.5) * 0.55;
    particles.push({
      x,
      y,
      vx: 0,
      vy: 0,
      bx: x,
      by: y,
      size: sizeFactor,
      color: PALETTE[Math.floor(rand() * PALETTE.length)],
      angle,
      reach: size * (0.16 + rand() * 0.28),
      phase: rand() * Math.PI * 2,
      speed: 0.7 + rand() * 0.9 + bias,
    });
  };

  // Particles along the flow edges give the mark its connected-node silhouette.
  for (const [start, end] of EDGES) {
    const [ax, ay] = NODES[start];
    const [bx, by] = NODES[end];
    const steps = Math.max(4, Math.round(11 * countScale));
    for (let step = 0; step <= steps; step += 1) {
      const t = step / steps;
      const jitterX = (rand() - 0.5) * 0.012;
      const jitterY = (rand() - 0.5) * 0.012;
      add(ax + (bx - ax) * t + jitterX, ay + (by - ay) * t + jitterY, 1.25 + rand() * 0.9);
    }
  }

  // Node clusters act as the glowing junctions in the symbol.
  NODES.forEach(([nx, ny], nodeIndex) => {
    const cluster = nodeIndex === 2 ? 10 : 7;
    for (let index = 0; index < cluster; index += 1) {
      const ring = (index / cluster) * Math.PI * 2;
      const offset = index === 0 ? 0 : 0.032 + rand() * 0.026;
      add(nx + Math.cos(ring) * offset, ny + Math.sin(ring) * offset, index === 0 ? 2.7 : 1.8 + rand() * 0.8);
    }
  });

  return particles;
}

interface LogoProps {
  size?: number;
}

/**
 * Original geometric LEADFORGE mark rendered as particles on canvas.
 * On pointer hover the particles drift apart organically and spring back on leave.
 * Reduced-motion and small screens render a static version; the rAF loop is cleaned up.
 */
export function ParticleLogo({ size = 38 }: LogoProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const particlesRef = useRef<Particle[]>([]);
  const scatterRef = useRef(0);
  const targetScatterRef = useRef(0);
  const rafRef = useRef<number | null>(null);
  const runningRef = useRef(false);
  const staticModeRef = useRef(false);
  const [animateAllowed, setAnimateAllowed] = useState(true);

  const draw = useCallback((time: number) => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const scatter = scatterRef.current;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    if (canvas.width !== Math.round(size * dpr) || canvas.height !== Math.round(size * dpr)) {
      canvas.width = Math.round(size * dpr);
      canvas.height = Math.round(size * dpr);
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, size, size);

    // Soft violet halo.
    const halo = ctx.createRadialGradient(size * 0.5, size * 0.5, 0, size * 0.5, size * 0.5, size * 0.65);
    halo.addColorStop(0, `rgba(139, 92, 246, ${0.2 - scatter * 0.08})`);
    halo.addColorStop(0.55, `rgba(34, 211, 238, ${0.08 - scatter * 0.03})`);
    halo.addColorStop(1, "rgba(0,0,0,0)");
    ctx.fillStyle = halo;
    ctx.fillRect(0, 0, size, size);

    // Connecting flow lines fade while particles are scattered.
    const lineAlpha = Math.max(0, 1 - scatter * 1.15);
    if (lineAlpha > 0.01) {
      ctx.lineCap = "round";
      for (const [start, end] of EDGES) {
        const [ax, ay] = NODES[start];
        const [bx, by] = NODES[end];
        const gradient = ctx.createLinearGradient(ax * size, ay * size, bx * size, by * size);
        gradient.addColorStop(0, `rgba(168, 85, 247, ${0.55 * lineAlpha})`);
        gradient.addColorStop(1, `rgba(34, 211, 238, ${0.5 * lineAlpha})`);
        ctx.strokeStyle = gradient;
        ctx.lineWidth = Math.max(1, size * 0.045);
        ctx.beginPath();
        ctx.moveTo(ax * size, ay * size);
        ctx.lineTo(bx * size, by * size);
        ctx.stroke();
      }
      // Glow cores at each junction.
      NODES.forEach(([nx, ny], index) => {
        const radius = (index === 2 ? 0.085 : 0.06) * size * lineAlpha;
        const core = ctx.createRadialGradient(nx * size, ny * size, 0, nx * size, ny * size, radius * 2.4);
        core.addColorStop(0, `rgba(255,255,255,${0.85 * lineAlpha})`);
        core.addColorStop(0.35, index === 2 ? `rgba(34,211,238,${0.85 * lineAlpha})` : `rgba(168,85,247,${0.8 * lineAlpha})`);
        core.addColorStop(1, "rgba(0,0,0,0)");
        ctx.fillStyle = core;
        ctx.beginPath();
        ctx.arc(nx * size, ny * size, radius * 2.4, 0, Math.PI * 2);
        ctx.fill();
      });
    }

    for (const particle of particlesRef.current) {
      const glow = ctx.createRadialGradient(particle.x, particle.y, 0, particle.x, particle.y, particle.size * 3.2);
      glow.addColorStop(0, particle.color);
      glow.addColorStop(1, "rgba(0,0,0,0)");
      ctx.globalAlpha = 0.28 + (1 - scatter) * 0.32;
      ctx.fillStyle = glow;
      ctx.beginPath();
      ctx.arc(particle.x, particle.y, particle.size * 3.2, 0, Math.PI * 2);
      ctx.fill();
      ctx.globalAlpha = 0.72 + (1 - scatter) * 0.28;
      ctx.fillStyle = particle.color;
      ctx.beginPath();
      ctx.arc(particle.x, particle.y, particle.size, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;
    void time;
  }, [size]);

  const step = useCallback(
    (time: number) => {
      const target = targetScatterRef.current;
      scatterRef.current += (target - scatterRef.current) * 0.1;
      const scatter = scatterRef.current;
      const center = size / 2;
      let energy = Math.abs(target - scatter);

      for (const particle of particlesRef.current) {
        if (staticModeRef.current || scatter < 0.005) {
          particle.vx += (particle.bx - particle.x) * 0.08;
          particle.vy += (particle.by - particle.y) * 0.08;
        } else {
          const wobble = Math.sin(time * 0.0021 * particle.speed + particle.phase) * 0.22;
          const pulse = 0.74 + Math.sin(time * 0.0016 * particle.speed + particle.phase * 1.7) * 0.2;
          const tx = particle.bx + Math.cos(particle.angle + wobble) * particle.reach * scatter * pulse;
          const ty = particle.by + Math.sin(particle.angle + wobble) * particle.reach * scatter * pulse;
          particle.vx += (tx - particle.x) * 0.045;
          particle.vy += (ty - particle.y) * 0.045;
        }
        particle.vx *= 0.87;
        particle.vy *= 0.87;
        particle.x += particle.vx;
        particle.y += particle.vy;
        particle.x = Math.max(particle.size + 1, Math.min(size - particle.size - 1, particle.x));
        particle.y = Math.max(particle.size + 1, Math.min(size - particle.size - 1, particle.y));
        energy = Math.max(
          energy,
          Math.abs(particle.vx) + Math.abs(particle.vy),
          Math.abs(particle.x - particle.bx) * 0.05,
          Math.abs(particle.y - particle.by) * 0.05,
        );
      }
      void center;
      draw(time);

      if (energy > 0.035) {
        rafRef.current = window.requestAnimationFrame(step);
      } else {
        runningRef.current = false;
        rafRef.current = null;
        // Snap to rest for a crisp final frame.
        if (target === 0) {
          for (const particle of particlesRef.current) {
            particle.x = particle.bx;
            particle.y = particle.by;
            particle.vx = 0;
            particle.vy = 0;
          }
          scatterRef.current = 0;
          draw(performance.now());
        }
      }
    },
    [draw, size],
  );

  const startLoop = useCallback(() => {
    if (runningRef.current || staticModeRef.current) return;
    runningRef.current = true;
    rafRef.current = window.requestAnimationFrame(step);
  }, [step]);

  useEffect(() => {
    const motionQuery = window.matchMedia?.("(prefers-reduced-motion: reduce)");
    const compactQuery = window.matchMedia?.("(max-width: 640px)");
    const updateMode = () => {
      const reduced = Boolean(motionQuery?.matches);
      const compact = Boolean(compactQuery?.matches);
      staticModeRef.current = reduced || compact;
      setAnimateAllowed(!staticModeRef.current);
      particlesRef.current = buildParticles(size, compact);
      scatterRef.current = 0;
      targetScatterRef.current = 0;
      draw(performance.now());
    };
    updateMode();
    motionQuery?.addEventListener?.("change", updateMode);
    compactQuery?.addEventListener?.("change", updateMode);
    return () => {
      motionQuery?.removeEventListener?.("change", updateMode);
      compactQuery?.removeEventListener?.("change", updateMode);
      if (rafRef.current !== null) window.cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
      runningRef.current = false;
    };
  }, [draw, size]);

  const onEnter = () => {
    if (!animateAllowed || staticModeRef.current) return;
    targetScatterRef.current = 1;
    startLoop();
  };

  const onLeave = () => {
    targetScatterRef.current = 0;
    startLoop();
  };

  return (
    <canvas
      ref={canvasRef}
      width={size}
      height={size}
      style={{ width: size, height: size }}
      className="shrink-0 cursor-pointer select-none"
      data-testid="particle-logo"
      role="img"
      aria-label="LEADFORGE AI geometric particle logo"
      onPointerEnter={onEnter}
      onPointerLeave={onLeave}
    />
  );
}

export function BrandLogo({ compact = false }: { compact?: boolean }) {
  return (
    <span className="flex items-center gap-2.5">
      <ParticleLogo size={compact ? 34 : 40} />
      {!compact && (
        <span className="flex flex-col leading-none">
          <span className="font-display text-[17px] font-bold tracking-[0.08em] text-white">
            LEAD<span className="text-gradient">FORGE</span>
          </span>
          <span className="mt-1 text-[9px] font-semibold uppercase tracking-[0.36em] text-slate-400">
            AI Lead Intelligence
          </span>
        </span>
      )}
    </span>
  );
}
