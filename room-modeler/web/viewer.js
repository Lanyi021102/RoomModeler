import {
  AgXToneMapping, Box3, Box3Helper, Color, DirectionalLight, Group, HemisphereLight, MeshStandardMaterial,
  OrthographicCamera, PCFShadowMap, PerspectiveCamera, PMREMGenerator, Scene, Sphere, Vector3, WebGLRenderer,
} from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { GTAOPass } from 'three/addons/postprocessing/GTAOPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { ShaderPass } from 'three/addons/postprocessing/ShaderPass.js';
import { FXAAShader } from 'three/addons/shaders/FXAAShader.js';
import { cutawayKind, projectedFrame, stageCamera } from './studio.js';
export { buildOutliner } from './catalog.js';

const chunkSize = 512 * 1024;

export async function readAsset(project, variant, asset, isCurrent) {
  const bridge = window.webkit.messageHandlers.roomModel;
  let bytes;
  for (let offset = 0; isCurrent();) {
    const { length, chunk } = await bridge.postMessage({ project, variant, asset, offset });
    if (!isCurrent()) return;
    bytes ??= new Uint8Array(length);
    const data = atob(chunk);
    if (!data.length || offset + data.length > bytes.length || data.length > chunkSize) {
      throw new Error('模型文件读取不完整');
    }
    for (let i = 0; i < data.length; i++) bytes[offset + i] = data.charCodeAt(i);
    offset += data.length;
    if (offset === bytes.length) return bytes.buffer;
  }
}

function disposeModel(model) {
  const meshes = new Set();
  const materials = new Set();
  const textures = new Set();
  model.traverse((object) => {
    if (!object.isMesh) return;
    meshes.add(object.geometry);
    for (const material of [object.material].flat()) materials.add(material);
  });
  for (const mesh of meshes) mesh.dispose();
  for (const material of materials) {
    for (const value of Object.values(material)) if (value?.isTexture) textures.add(value);
    material.dispose();
  }
  for (const texture of textures) {
    texture.image?.close?.();
    texture.dispose();
  }
}

function renderSurface(viewport, label) {
  const renderer = new WebGLRenderer({ antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.toneMapping = AgXToneMapping;
  renderer.domElement.setAttribute('aria-label', label);
  renderer.domElement.tabIndex = 0;
  viewport.appendChild(renderer.domElement);
  return renderer;
}

function lightScene(world) {
  world.add(new HemisphereLight(0xe9f1ff, 0xa6a6a3, 1.55));
  const sun = new DirectionalLight(0xffefd9, 2.35);
  sun.position.set(4, 8, 5);
  world.add(sun, sun.target);
  return sun;
}

function studioEffects(renderer, world, camera) {
  if (!renderer.extensions.has('EXT_color_buffer_float')) return;
  const composer = new EffectComposer(renderer);
  const pixelRatio = Math.min(window.devicePixelRatio, 1.3);
  composer.setPixelRatio(pixelRatio);
  const occlusion = new GTAOPass(world, camera, 1, 1, undefined,
    {radius:.24, thickness:.18, samples:12, distanceFallOff:1}, {radius:5, samples:8});
  occlusion.blendIntensity = .68;
  composer.addPass(new RenderPass(world, camera));
  composer.addPass(occlusion);
  composer.addPass(new OutputPass());
  const antialias = new ShaderPass(FXAAShader);
  composer.addPass(antialias);
  return {
    setSize(width, height) {
      composer.setSize(width, height);
      antialias.uniforms.resolution.value.set(1/(width*pixelRatio), 1/(height*pixelRatio));
    },
    render() { composer.render(); },
  };
}

function fitCamera(camera, controls, sphere, direction, padding) {
  const angle = Math.atan(Math.tan(camera.fov * Math.PI / 360) * Math.min(camera.aspect, 1));
  const distance = Math.max(.04, sphere.radius) / Math.sin(angle) * padding;
  controls.target.copy(sphere.center);
  camera.position.copy(sphere.center).addScaledVector(direction, distance);
  camera.near = Math.max(.004, sphere.radius * .002);
  camera.far = Math.max(60, distance * 12);
  camera.updateProjectionMatrix();
  controls.minDistance = Math.min(.15, distance / 4);
  controls.maxDistance = distance * 5;
  controls.update();
}

function createPartViewer(viewport) {
  const renderer = renderSurface(viewport, '选中构件的三维预览');
  const world = new Scene();
  world.background = new Color('#edf0f3');
  lightScene(world);
  const camera = new PerspectiveCamera(39, 1, .01, 60);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enablePan = false;
  controls.listenToKeyEvents(renderer.domElement);
  const parts = new Group();
  world.add(parts);
  function render() {
    if (viewport.clientWidth && viewport.clientHeight) renderer.render(world, camera);
  }
  function resize() {
    const {clientWidth:width, clientHeight:height} = viewport;
    if (!width || !height) return;
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
  }
  controls.addEventListener('change', render);
  new ResizeObserver(() => { resize(); render(); }).observe(viewport);
  return {
    clear() { parts.clear(); render(); },
    show(meshes, bounds) {
      parts.clear();
      for (const mesh of meshes) {
        const instance = mesh.clone(false);
        instance.matrix.copy(mesh.matrixWorld);
        instance.matrixAutoUpdate = false;
        parts.add(instance);
      }
      resize();
      const direction = new Vector3(1, .62, 1.15).normalize();
      fitCamera(camera, controls, bounds.getBoundingSphere(new Sphere()), direction, 1.05);
      render();
    },
  };
}

export function create({ viewport, message, resetButton, ceilingButton, wallsButton, partViewport, onInspect, onLoad }) {
  const renderer = renderSurface(viewport, '可交互的三维房间模型');
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = PCFShadowMap;

  const world = new Scene();
  world.background = new Color('#afb8c5');
  const sun = lightScene(world);
  sun.castShadow = true;
  sun.shadow.autoUpdate = false;
  sun.shadow.mapSize.set(1024, 1024);
  sun.shadow.normalBias = .009;
  sun.shadow.radius = 8;
  sun.shadow.intensity = .88;
  const studio = new RoomEnvironment();
  const generator = new PMREMGenerator(renderer);
  world.environment = generator.fromScene(studio, .06).texture;
  world.environmentIntensity = .29;
  studio.dispose();
  generator.dispose();

  const camera = new OrthographicCamera(-1, 1, 1, -1, .02, 300);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.minZoom = .28;
  controls.maxZoom = 16;
  controls.listenToKeyEvents(renderer.domElement);
  controls.addEventListener('change', render);
  const white = new MeshStandardMaterial({ color: 0xe3e8ef, roughness: .82 });
  const loader = new GLTFLoader();
  const bounds = new Box3();
  const frame = new Sphere();
  const highlight = new Box3Helper(new Box3(), 0x3366b2);
  highlight.material.depthTest = false;
  highlight.renderOrder = 5;
  highlight.visible = false;
  world.add(highlight);
  let active;
  let request;
  let aspect = 1;
  let lastWidth = 0, lastHeight = 0;
  let halfHeight = 1;
  let cameraFrame = null;
  const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
  let frameQueued = false;
  let effects;
  let showCeiling = false;
  let showWalls = false;
  let selection;
  let inspectedMeshes = new Set();
  let partViewer;
  try { effects = studioEffects(renderer, world, camera); }
  catch (error) { console.warn('实时接触阴影:', error); }

  function draw() {
    if (!viewport.clientWidth || !viewport.clientHeight) return;
    if (effects && active) effects.render();
    else renderer.render(world, camera);
  }

  function render() {
    if (frameQueued) return;
    frameQueued = true;
    requestAnimationFrame(() => {
      frameQueued = false;
      draw();
    });
  }

  function updateFrustum() {
    camera.top = halfHeight;
    camera.bottom = -halfHeight;
    camera.left = -halfHeight * aspect;
    camera.right = halfHeight * aspect;
    camera.updateProjectionMatrix();
  }

  function resize() {
    const { clientWidth: width, clientHeight: height } = viewport;
    if (!width || !height || (lastWidth === width && lastHeight === height)) return;
    lastWidth = width;
    lastHeight = height;
    renderer.setSize(width, height, false);
    effects?.setSize(width, height);
    aspect = width / height;
    updateFrustum();
    if (active) draw();
  }

  function stopCamera() {
    if (cameraFrame !== null) cancelAnimationFrame(cameraFrame);
    cameraFrame = null;
  }
  controls.addEventListener('start', stopCamera);
  renderer.domElement.addEventListener('keydown', stopCamera);

  function fitStage(meshes, center, direction, padding, animate = false) {
    stopCamera();
    const distance = Math.max(2, frame.radius * 3.5);
    const endView = camera.clone();
    endView.position.copy(center).addScaledVector(direction, distance);
    endView.lookAt(center);
    endView.updateMatrixWorld();
    const extent = projectedFrame(meshes, endView);
    if (extent.isEmpty()) return;
    const size = extent.getSize(new Vector3());
    const {x, y} = extent.getCenter(new Vector3());
    const endTarget = new Vector3(x, y, 0).applyQuaternion(endView.quaternion).add(center);
    const startTarget = controls.target.clone();
    const startRotation = camera.quaternion.clone();
    const startDistance = camera.position.distanceTo(startTarget);
    const startHeight = halfHeight / camera.zoom;
    const endHeight = Math.max(.04, size.y/2, size.x/(aspect*2)) * padding;
    const axis = new Vector3();
    camera.zoom = 1;
    camera.near = .015;
    camera.far = Math.max(25, distance * 3);
    const start = performance.now();
    function move(now) {
      const instant = !animate || reducedMotion.matches || document.hidden || !viewport.clientWidth;
      const t = instant ? 1 : Math.max(0, Math.min(1, (now - start) / 340));
      const eased = 1 - (1 - t) ** 3;
      controls.target.lerpVectors(startTarget, endTarget, eased);
      camera.quaternion.slerpQuaternions(startRotation, endView.quaternion, eased);
      axis.set(0,0,1).applyQuaternion(camera.quaternion);
      camera.position.copy(controls.target).addScaledVector(axis, startDistance + (distance - startDistance) * eased);
      halfHeight = startHeight * (endHeight / startHeight) ** eased;
      updateFrustum();
      controls.update();
      if (t === 1) draw();
      else render();
      cameraFrame = t < 1 ? requestAnimationFrame(move) : null;
    }
    move(start);
  }

  function frameModel(animate = false) {
    if (!active) return;
    resize();
    fitStage(active.materials.map(([mesh])=>mesh).filter((mesh)=>mesh.visible), frame.center, active.direction, 1.1, animate);
  }

  function applyVisibility() {
    for (const ceiling of active.ceilings) ceiling.visible = showCeiling;
    for (const wall of active.walls) wall.visible = showWalls || inspectedMeshes.has(wall);
    ceilingButton.hidden = !active.ceilings.length;
    ceilingButton.setAttribute('aria-pressed', String(showCeiling));
    ceilingButton.textContent = showCeiling ? '隐藏天花' : '显示天花';
    wallsButton.hidden = !active.walls.length;
    wallsButton.setAttribute('aria-pressed', String(showWalls));
    wallsButton.textContent = showWalls ? '隐藏侧墙' : '显示侧墙';
    sun.shadow.needsUpdate = true;
  }

  function applyView(whitebox) {
    for (const [mesh, material] of active.materials) mesh.material = whitebox ? white : material;
    applyVisibility();
    resetButton.hidden = false;
    message.hidden = true;
    render();
  }

  function inspect(focus) {
    highlight.visible = false;
    inspectedMeshes.clear();
    if (!selection || !active) {
      if (active) applyVisibility();
      partViewer?.clear();
      onInspect(null);
      render();
      return;
    }
    const meshes = inspectedMeshes;
    for (const target of selection.targets) {
      const byId = active.byId.get(target.id);
      if (byId) { byId.forEach((mesh)=>meshes.add(mesh)); continue; }
      for (const name of target.names || [target.name]) active.byName.get(name)?.forEach((mesh)=>meshes.add(mesh));
    }
    const box = new Box3();
    const materials = new Set();
    for (const mesh of meshes) {
      box.expandByObject(mesh);
      for (const material of [active.sourceMaterials.get(mesh)].flat()) if (material.name) materials.add(material.name);
    }
    partViewer?.clear();
    applyVisibility();
    if (box.isEmpty()) {
      onInspect({count:0});
      render();
      return;
    }
    if (selection.category.includes('天花') && !showCeiling) {
      showCeiling = true;
      applyView(request.whitebox);
    }
    highlight.box.copy(box).expandByScalar(.008);
    highlight.visible = true;
    if (focus) {
      resize();
      const direction = camera.position.clone().sub(controls.target).normalize();
      fitStage(meshes, box.getCenter(new Vector3()), direction, 1.35, true);
    }
    const {x, y, z} = box.getSize(new Vector3());
    let preview = true;
    try {
      partViewer ??= createPartViewer(partViewport);
      partViewer.show(meshes, box);
    } catch (error) {
      preview = false;
      console.warn('Component preview:', error);
    }
    onInspect({size:[x,z,y], materials:[...materials], count:meshes.size, preview});
    render();
  }

  function release() {
    stopCamera();
    highlight.visible = false;
    partViewer?.clear();
    if (active) {
      for (const [mesh, material] of active.materials) mesh.material = material;
      world.remove(active.model);
      disposeModel(active.model);
      active = undefined;
    }
    inspectedMeshes.clear();
  }

  resetButton.addEventListener('click', () => frameModel(true));
  ceilingButton.addEventListener('click', () => {
    if (!active || !request) return;
    showCeiling = !showCeiling;
    applyView(request.whitebox);
    if (selection?.category.includes('天花')) {
      highlight.visible = showCeiling;
      render();
    }
  });
  wallsButton.addEventListener('click', () => {
    if (!active) return;
    showWalls = !showWalls;
    applyVisibility();
    render();
  });
  new ResizeObserver(resize).observe(viewport);

  return {
    async show(project, variant, whitebox, reference, items = []) {
      const key = `${project}/${variant}`;
      if (request?.key === key) {
        request.whitebox = whitebox;
        if (active?.key === key) { resize(); applyView(whitebox); }
        return;
      }
      const pending = { key, whitebox };
      request = pending;
      release();
      resetButton.hidden = ceilingButton.hidden = wallsButton.hidden = true;
      message.textContent = '正在载入三维模型…';
      message.hidden = false;
      render();
      try {
        const data = await readAsset(project, variant, 'geometry', () => request === pending);
        if (!data) return;
        const { scene: model } = await loader.parseAsync(data, '');
        if (request !== pending) {
          disposeModel(model);
          return;
        }
        const materials = [];
        const ceilings = [], walls = [];
        const byId = new Map(), byName = new Map();
        const byItem = new Map(items.map((item)=>[item.id,item]));
        bounds.setFromObject(model);
        const stage = stageCamera(reference, items, bounds);
        model.traverse((object) => {
          if (object.isMesh) {
            materials.push([object, object.material]);
            object.castShadow = [object.material].flat().every((material)=>!material.transparent && !material.transmission);
            object.receiveShadow = true;
            let node = object;
            while (node.parent && !node.userData.name && !node.userData.component_id) node = node.parent;
            const id = node.userData.component_id;
            const name = node.userData.name || object.name;
            const cutaway = cutawayKind(object, node, byItem.get(id), stage);
            if (cutaway === 'ceiling') ceilings.push(object);
            if (cutaway === 'wall') walls.push(object);
            if (id) {
              if (!byId.has(id)) byId.set(id, []);
              byId.get(id).push(object);
            }
            if (!byName.has(name)) byName.set(name, []);
            byName.get(name).push(object);
          }
        });
        if (!materials.length || bounds.isEmpty()) throw new Error('模型里没有可显示的构件');
        bounds.getBoundingSphere(frame);
        active = { key, model, materials, ceilings, walls, byId, byName, sourceMaterials:new Map(materials), direction:stage.direction };
        world.add(model);
        const radius = frame.radius * 1.3;
        sun.position.copy(frame.center).addScaledVector(stage.light, radius * 2.4);
        sun.target.position.copy(frame.center);
        Object.assign(sun.shadow.camera, {left:-radius, right:radius, top:radius, bottom:-radius, near:.025, far:radius*5});
        sun.shadow.camera.updateProjectionMatrix();
        applyView(pending.whitebox);
        frameModel();
        inspect(!!selection);
        onLoad?.();
      } catch (error) {
        if (request !== pending) return;
        request = undefined;
        message.textContent = '无法显示三维模型，可以导出文件后在 Blender 打开。';
        console.warn('Room model preview:', error);
      }
    },
    select(node, focus = false) {
      if (!node) stopCamera();
      selection = node;
      inspect(focus);
    },
    clear() {
      request = undefined;
      selection = undefined;
      showCeiling = false;
      showWalls = false;
      release();
      viewport.replaceChildren(renderer.domElement);
    },
  };
}
