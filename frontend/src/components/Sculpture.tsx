import { useEffect, useRef, useState } from 'react';
import { useReducedMotion } from 'framer-motion';
import { usePreferences } from '../app/preferences';

type Form = 'knot' | 'wave' | 'stack';

export default function Sculpture({
  form = 'knot',
  value = 0,
  paused = false,
}: {
  form?: Form;
  value?: number;
  paused?: boolean;
}) {
  const root = useRef<HTMLDivElement>(null);
  const { lakeImage, appearance } = usePreferences();
  const night = appearance.mode === 'dark';
  const reduced = useReducedMotion();
  const [ready, setReady] = useState(false);
  const target = useRef(value);
  const stop = useRef(paused);
  useEffect(() => {
    target.current = value;
    stop.current = paused;
  }, [value, paused]);
  useEffect(() => {
    const host = root.current!;
    let cancelled = false;
    let dispose: (() => void) | undefined;
    const mount = async () => {
      const THREE = await import('three');
      if (cancelled) return;
      const texture = await new THREE.TextureLoader().loadAsync(lakeImage);
      if (cancelled) {
        texture.dispose();
        return;
      }
      const canvas = document.createElement('canvas');
      const context = canvas.getContext('webgl2', { alpha: true, antialias: true });
      if (!context) {
        texture.dispose();
        return;
      }
      const renderer = new THREE.WebGLRenderer({ canvas, context, alpha: true, antialias: true });
      const scene = new THREE.Scene();
      const camera = new THREE.PerspectiveCamera(32, 1, 0.1, 40);
      camera.position.z = 10;
      texture.wrapS = THREE.RepeatWrapping;
      const material = new THREE.ShaderMaterial({
        uniforms: { panorama: { value: texture }, night: { value: night } },
        vertexShader: `
          varying vec3 n, v;
          void main() {
            vec4 p = modelViewMatrix * vec4(position, 1.);
            v = p.xyz;
            n = normalMatrix * normal;
            gl_Position = projectionMatrix * p;
          }`,
        fragmentShader: `
          varying vec3 n, v;
          uniform sampler2D panorama;
          uniform bool night;
          void main() {
            vec3 N = normalize(n), V = normalize(v);
            vec3 R = reflect(V, N);
            float f = pow(1. - abs(dot(N, V)), 3.);
            vec2 uv = vec2(atan(R.z, R.x) / 3.14159 + .42, .34 + asin(R.y) * .39);
            vec3 lake = texture2D(panorama, uv).rgb;
            vec3 c = mix(lake, vec3(.09,.075,.10), .89 * smoothstep(.02,.10,-R.y) * smoothstep(-.46,-.16,R.y));
            c *= .64 + .48*smoothstep(-.3,.55,R.y);
            c += .2 * smoothstep(.57,.65,R.y);
            c += .34 * smoothstep(.9,.98,abs(R.x));
            c += vec3(.60,.48,.36)*pow(max(0.,dot(R, normalize(vec3(.72,.27,.42)))),28.);
            c = mix(c,vec3(.63,.74,.84),f*.7);
            c += .46*pow(max(0.,dot(R,normalize(vec3(-.4,.23,.7)))),80.);
            if (night) {
              c += vec3(.95,.54,.28) * smoothstep(.92,.995,abs(R.z));
              c += vec3(.40,.52,.73) * smoothstep(.63,.81,R.y);
            }
            gl_FragColor = vec4(c,1.);
          }`,
      });
      const group = new THREE.Group();
      const geometry =
        form === 'stack'
          ? new THREE.TorusGeometry(1.37, 0.18, 22, 88)
          : new THREE.TorusKnotGeometry(
              1.24,
              form === 'knot' ? 0.47 : 0.21,
              240,
              40,
              form === 'knot' ? 2 : 3,
              form === 'knot' ? 3 : 7,
            );
      geometry.center();
      for (let i = 0; i < (form === 'stack' ? 10 : 1); i++) group.add(new THREE.Mesh(geometry, material));
      scene.add(group);
      host.appendChild(canvas);
      const resize = new ResizeObserver(() => {
        const w = Math.max(host.clientWidth, 1);
        renderer.setSize(Math.min(w * window.devicePixelRatio, 920), Math.min(w * window.devicePixelRatio, 920), false);
        render();
        setReady(true);
      });
      let dx = 0,
        dy = 0,
        rx = 0,
        ry = 0,
        phase = 0,
        amount = target.current;
      let last = 0,
        frame = 0,
        visible = false,
        dragging = false;
      const render = () => {
        group.rotation.set(0.32 + rx + Math.sin(phase) * 0.22, ry + phase * 0.57, -0.34 + phase * 0.19);
        group.position.y = Math.sin(phase * 2) * 0.09;
        if (form === 'stack') {
          group.rotation.z = -0.5;
          group.children.forEach((ring, i) => {
            const h = (i - 4.5) / 4.5;
            ring.position.y = h * (1.08 + amount * 0.53);
            ring.rotation.x = 1.33 + Math.sin(phase * 3 + h * 3) * 0.19;
            ring.scale.setScalar(0.86 + 0.2 * Math.cos(h * 2.8 + phase * 4 + amount * 4));
          });
        }
        renderer.render(scene, camera);
      };
      const tick = (now: number) => {
        if (!visible) return;
        frame = requestAnimationFrame(tick);
        if (now - last < 32) return;
        const still = reduced || stop.current;
        if (stop.current || (reduced && target.current === amount && last)) return;
        if (!still && !dragging) phase += Math.min(55, now - last) * 0.00047;
        last = now;
        rx += (dy - rx) * 0.12;
        ry += (dx - ry) * 0.12;
        amount = reduced ? target.current : amount + (target.current - amount) * 0.13;
        render();
      };
      const observer = new IntersectionObserver(([entry]) => {
        visible = entry.isIntersecting;
        cancelAnimationFrame(frame);
        if (visible) frame = requestAnimationFrame(tick);
      });
      observer.observe(host);
      resize.observe(host);
      let start = 0;
      canvas.onpointerdown = (e) => {
        canvas.setPointerCapture(e.pointerId);
        start = e.clientX - dx * 82;
        dragging = true;
      };
      canvas.onlostpointercapture = () => {
        dragging = false;
      };
      canvas.onpointermove = (e) => {
        if (dragging) dx = (e.clientX - start) / 82;
        if (!reduced && !stop.current) dy = e.offsetY / canvas.clientHeight - 0.5;
        if (dragging && (reduced || stop.current)) {
          ry = dx;
          render();
        }
      };
      dispose = () => {
        cancelAnimationFrame(frame);
        observer.disconnect();
        resize.disconnect();
        geometry.dispose();
        material.dispose();
        texture.dispose();
        renderer.dispose();
        canvas.remove();
      };
    };
    setReady(false);
    mount().catch(() => {
      if (!cancelled) setReady(false);
    });
    return () => {
      cancelled = true;
      dispose?.();
    };
  }, [form, lakeImage, night, reduced]);
  return <div ref={root} aria-hidden="true" className={`sculpture ${form} ${ready ? 'rendered' : ''}`} />;
}
