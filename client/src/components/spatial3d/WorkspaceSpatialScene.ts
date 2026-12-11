import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import type { GitStatusState, KiloStatus, OllamaStatus, TreeEntry } from '../../types/ide';
import {
  createArchitecturalGridTexture,
  createRadialShadowTexture,
  detectSoftwareWebGL,
  fileAccentHex,
  getFinishPalette,
  type SpatialFinish,
} from './materials';

export type CameraPreset = 'overview' | 'core' | 'top' | 'horizon';

export interface SpatialNodeSelection {
  kind: 'core' | 'module' | 'file';
  id: string;
  label: string;
  path?: string;
  moduleName?: string;
  fileCount?: number;
  sizeBytes?: number;
  gitStatus?: string;
  isActiveOpen?: boolean;
  subtitle: string;
}

export interface SpatialSceneInput {
  rootName: string;
  tree: TreeEntry[];
  gitStatus: GitStatusState;
  ollamaStatus: OllamaStatus | null;
  kiloStatus: KiloStatus | null;
  activeTabPath: string | null;
  activeModel: string;
  isDark: boolean;
  finish: SpatialFinish;
  exploded: number; // 0..1
  autoOrbit: boolean;
  filterQuery: string;
}

interface ModuleClusterSpec {
  name: string;
  path: string;
  files: Array<{ name: string; path: string; size: number }>;
}

interface InteractiveTower {
  group: THREE.Group;
  hitMesh: THREE.Mesh;
  capMesh: THREE.Mesh;
  bodyMat: THREE.MeshStandardMaterial;
  capMat: THREE.MeshStandardMaterial;
  baseY: number;
  islandLiftWeight: number;
  towerLiftWeight: number;
  selection: SpatialNodeSelection;
}

interface IslandCluster {
  group: THREE.Group;
  baseY: number;
  liftWeight: number;
  conduitCurve: THREE.CatmullRomCurve3;
  tracerMesh: THREE.Mesh;
  tracerSpeed: number;
  tracerPhase: number;
}

// Pre-allocated math helpers outside the render loop (zero GC in tick)
const _vecA = new THREE.Vector3();
const _vecB = new THREE.Vector3();

function collectFilesRecursive(entry: TreeEntry, out: Array<{ name: string; path: string; size: number }>, cap = 48): void {
  if (out.length >= cap) return;
  if (entry.type === 'file') {
    out.push({ name: entry.name, path: entry.path, size: entry.size ?? 1200 });
    return;
  }
  if (entry.children) {
    for (const child of entry.children) {
      if (out.length >= cap) break;
      collectFilesRecursive(child, out, cap);
    }
  }
}

function buildClusterSpecs(tree: TreeEntry[]): ModuleClusterSpec[] {
  const clusters: ModuleClusterSpec[] = [];
  const rootFiles: Array<{ name: string; path: string; size: number }> = [];

  for (const node of tree) {
    if (node.type === 'dir') {
      const files: Array<{ name: string; path: string; size: number }> = [];
      collectFilesRecursive(node, files, 36);
      if (files.length > 0 || (node.children && node.children.length > 0)) {
        clusters.push({
          name: node.name,
          path: node.path,
          files: files.slice(0, 12),
        });
      }
    } else {
      rootFiles.push({ name: node.name, path: node.path, size: node.size ?? 1200 });
    }
  }

  if (rootFiles.length > 0) {
    clusters.push({
      name: 'root',
      path: '.',
      files: rootFiles.slice(0, 12),
    });
  }

  return clusters.slice(0, 8);
}

function createRoundedSlabGeometry(width: number, depth: number, height: number, bevel = 0.08): THREE.ExtrudeGeometry {
  const hw = width / 2;
  const hd = depth / 2;
  const r = Math.min(0.28, hw * 0.2, hd * 0.2);
  const shape = new THREE.Shape();
  shape.moveTo(-hw + r, -hd);
  shape.lineTo(hw - r, -hd);
  shape.quadraticCurveTo(hw, -hd, hw, -hd + r);
  shape.lineTo(hw, hd - r);
  shape.quadraticCurveTo(hw, hd, hw - r, hd);
  shape.lineTo(-hw + r, hd);
  shape.quadraticCurveTo(-hw, hd, -hw, hd - r);
  shape.lineTo(-hw, -hd + r);
  shape.quadraticCurveTo(-hw, -hd, -hw + r, -hd);

  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: Math.max(0.05, height - bevel * 2),
    bevelEnabled: true,
    bevelThickness: bevel,
    bevelSize: bevel,
    bevelSegments: 2,
  });
  geo.rotateX(-Math.PI / 2);
  geo.translate(0, bevel, 0);
  geo.computeVertexNormals();
  return geo;
}

export class WorkspaceSpatialScene {
  private container: HTMLElement;
  private isSoftwareGl: boolean;
  private renderer: THREE.WebGLRenderer;
  private scene: THREE.Scene;
  private camera: THREE.PerspectiveCamera;
  private controls: OrbitControls;
  private clock = new THREE.Clock();

  private envTexture: THREE.Texture | null = null;
  private groundMesh!: THREE.Mesh;
  private groundTexture: THREE.CanvasTexture | null = null;
  private shadowTexture: THREE.CanvasTexture;
  private keyLight!: THREE.DirectionalLight;
  private hemiLight!: THREE.HemisphereLight;
  private rimLight!: THREE.DirectionalLight;

  private workspaceGroup = new THREE.Group();
  private coreGroup = new THREE.Group();
  private coreCrystal!: THREE.Mesh;
  private coreGlassShell!: THREE.Mesh;
  private coreOllamaRing!: THREE.Mesh;
  private coreKiloRing!: THREE.Mesh;
  private coreHitMesh!: THREE.Mesh;

  private islands: IslandCluster[] = [];
  private towers: InteractiveTower[] = [];
  private clickableMeshes: THREE.Object3D[] = [];

  private raycaster = new THREE.Raycaster();
  private pointerNdc = new THREE.Vector2();
  private lastHoverRaycastAt = 0;
  private hoveredId: string | null = null;
  private selectedId: string | null = null;

  private explodedTarget = 0;
  private explodedCurrent = 0;
  private autoOrbit = true;
  private filterQuery = '';
  private currentPresetGoal: { pos: THREE.Vector3; target: THREE.Vector3 } | null = null;

  private frameId = 0;
  private disposed = false;
  private resizeObserver: ResizeObserver;
  private inputSnapshot: SpatialSceneInput;

  private onSelectNode: (sel: SpatialNodeSelection | null) => void;
  private onHoverNode: (sel: SpatialNodeSelection | null) => void;
  private onContextLostChange: (lost: boolean) => void;

  constructor(
    container: HTMLElement,
    initialInput: SpatialSceneInput,
    callbacks: {
      onSelectNode: (sel: SpatialNodeSelection | null) => void;
      onHoverNode: (sel: SpatialNodeSelection | null) => void;
      onContextLostChange: (lost: boolean) => void;
    }
  ) {
    this.container = container;
    this.inputSnapshot = initialInput;
    this.explodedTarget = initialInput.exploded;
    this.explodedCurrent = initialInput.exploded;
    this.autoOrbit = initialInput.autoOrbit;
    this.filterQuery = initialInput.filterQuery.trim().toLowerCase();
    this.onSelectNode = callbacks.onSelectNode;
    this.onHoverNode = callbacks.onHoverNode;
    this.onContextLostChange = callbacks.onContextLostChange;

    this.isSoftwareGl = detectSoftwareWebGL();
    this.renderer = new THREE.WebGLRenderer({
      antialias: !this.isSoftwareGl,
      powerPreference: 'high-performance',
    });
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.12;
    this.renderer.setPixelRatio(this.isSoftwareGl ? 1 : Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.shadowMap.enabled = !this.isSoftwareGl;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;

    const width = Math.max(320, container.clientWidth);
    const height = Math.max(240, container.clientHeight);
    this.renderer.setSize(width, height);
    this.renderer.domElement.style.display = 'block';
    this.renderer.domElement.style.width = '100%';
    this.renderer.domElement.style.height = '100%';
    container.appendChild(this.renderer.domElement);

    this.scene = new THREE.Scene();
    const palette = getFinishPalette(initialInput.finish, initialInput.isDark);
    this.scene.background = new THREE.Color(palette.sceneBg);
    this.scene.fog = new THREE.FogExp2(palette.sceneBg, 0.017);

    // Procedural RoomEnvironment studio reflections on every device
    const pmrem = new THREE.PMREMGenerator(this.renderer);
    this.envTexture = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
    this.scene.environment = this.envTexture;
    pmrem.dispose();

    this.camera = new THREE.PerspectiveCamera(42, width / height, 0.1, 180);
    this.camera.position.set(14.5, 11.5, 16.5);

    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = !this.isSoftwareGl;
    this.controls.dampingFactor = 0.06;
    this.controls.minDistance = 5;
    this.controls.maxDistance = 42;
    this.controls.maxPolarAngle = Math.PI * 0.47;
    this.controls.target.set(0, 1.2, 0);
    this.controls.addEventListener('start', () => {
      // Cancel scripted camera fly-to as soon as the user drags
      this.currentPresetGoal = null;
    });

    this.shadowTexture = createRadialShadowTexture();
    this.setupLighting();
    this.setupGround(initialInput.isDark, initialInput.finish);

    this.scene.add(this.workspaceGroup);
    this.buildCoreAssembly();
    this.rebuildWorkspaceClusters();

    if (!this.isSoftwareGl) {
      this.renderer.compile(this.scene, this.camera);
    }

    this.bindEvents();
    this.resizeObserver = new ResizeObserver(() => this.handleResize());
    this.resizeObserver.observe(container);

    this.startLoop();
  }

  private setupLighting(): void {
    this.hemiLight = new THREE.HemisphereLight(0xa5c8ff, 0x161b26, 0.85);
    this.scene.add(this.hemiLight);

    this.keyLight = new THREE.DirectionalLight(0xfff1dc, 2.2);
    this.keyLight.position.set(14, 22, 12);
    if (!this.isSoftwareGl) {
      this.keyLight.castShadow = true;
      this.keyLight.shadow.mapSize.set(1024, 1024);
      const d = 22;
      this.keyLight.shadow.camera.left = -d;
      this.keyLight.shadow.camera.right = d;
      this.keyLight.shadow.camera.top = d;
      this.keyLight.shadow.camera.bottom = -d;
      this.keyLight.shadow.camera.near = 2;
      this.keyLight.shadow.camera.far = 55;
      this.keyLight.shadow.bias = -0.0005;
      this.keyLight.shadow.normalBias = 0.02;
    }
    this.scene.add(this.keyLight);

    this.rimLight = new THREE.DirectionalLight(0x5798ff, 1.15);
    this.rimLight.position.set(-16, 10, -14);
    this.scene.add(this.rimLight);
  }

  private setupGround(isDark: boolean, finish: SpatialFinish): void {
    const maxAniso = this.renderer.capabilities.getMaxAnisotropy();
    this.groundTexture = createArchitecturalGridTexture(isDark, finish, maxAniso);
    const groundGeo = new THREE.CircleGeometry(65, 64);
    groundGeo.rotateX(-Math.PI / 2);
    const groundMat = new THREE.MeshStandardMaterial({
      map: this.groundTexture,
      roughness: 0.92,
      metalness: 0.08,
      polygonOffset: true,
      polygonOffsetFactor: 1,
      polygonOffsetUnits: 1,
    });
    this.groundMesh = new THREE.Mesh(groundGeo, groundMat);
    this.groundMesh.receiveShadow = !this.isSoftwareGl;
    this.groundMesh.position.y = -0.01;
    this.scene.add(this.groundMesh);
  }

  private buildCoreAssembly(): void {
    this.coreGroup.clear();
    const palette = getFinishPalette(this.inputSnapshot.finish, this.inputSnapshot.isDark);

    // Soft contact shadow directly under core
    const contactPlane = new THREE.Mesh(
      new THREE.PlaneGeometry(5.6, 5.6),
      new THREE.MeshBasicMaterial({
        map: this.shadowTexture,
        transparent: true,
        opacity: 0.55,
        depthWrite: false,
      })
    );
    contactPlane.rotation.x = -Math.PI / 2;
    contactPlane.position.y = 0.015;
    this.coreGroup.add(contactPlane);

    // 1. Stepped LatheGeometry foundation pedestal (grounded at y = 0)
    const lathePts = [
      new THREE.Vector2(0.0, 0.0),
      new THREE.Vector2(2.15, 0.0),
      new THREE.Vector2(2.15, 0.2),
      new THREE.Vector2(1.85, 0.28),
      new THREE.Vector2(1.72, 0.45),
      new THREE.Vector2(1.25, 0.52),
      new THREE.Vector2(0.0, 0.52),
    ];
    const plinthGeo = new THREE.LatheGeometry(lathePts, 36);
    const plinthMat = new THREE.MeshStandardMaterial({
      color: palette.islandBase,
      roughness: 0.55,
      metalness: 0.35,
      wireframe: palette.wireframe,
    });
    const plinth = new THREE.Mesh(plinthGeo, plinthMat);
    plinth.castShadow = !this.isSoftwareGl;
    plinth.receiveShadow = !this.isSoftwareGl;
    this.coreGroup.add(plinth);

    // 2. Anisotropic brushed metal stator ring
    const ringMat = new THREE.MeshPhysicalMaterial({
      color: palette.metalRing,
      metalness: 0.92,
      roughness: 0.18,
      anisotropy: 0.8,
      wireframe: palette.wireframe,
    });
    const statorTorus = new THREE.Mesh(new THREE.TorusGeometry(1.52, 0.075, 16, 48), ringMat);
    statorTorus.rotation.x = Math.PI / 2;
    statorTorus.position.y = 0.54;
    statorTorus.castShadow = !this.isSoftwareGl;
    this.coreGroup.add(statorTorus);

    // 3. Four structural corner pylons
    const pylonGeo = createRoundedSlabGeometry(0.24, 0.24, 1.5, 0.03);
    const pylonMat = new THREE.MeshStandardMaterial({
      color: palette.islandDeck,
      roughness: 0.4,
      metalness: 0.72,
      wireframe: palette.wireframe,
    });
    for (let i = 0; i < 4; i++) {
      const ang = (i * Math.PI) / 2 + Math.PI / 4;
      const pylon = new THREE.Mesh(pylonGeo, pylonMat);
      pylon.position.set(Math.cos(ang) * 1.48, 0.35, Math.sin(ang) * 1.48);
      pylon.rotation.y = -ang;
      pylon.castShadow = !this.isSoftwareGl;
      this.coreGroup.add(pylon);
    }

    // 4. Inner rotating neural icosahedron core
    const ollamaReachable = Boolean(this.inputSnapshot.ollamaStatus?.reachable);
    const crystalGeo = new THREE.IcosahedronGeometry(0.68, 1);
    const crystalMat = new THREE.MeshStandardMaterial({
      color: ollamaReachable ? 0x3b82f6 : 0xf59e0b,
      emissive: ollamaReachable ? 0x1d4ed8 : 0xb45309,
      emissiveIntensity: 0.9,
      roughness: 0.2,
      metalness: 0.4,
      flatShading: true,
    });
    this.coreCrystal = new THREE.Mesh(crystalGeo, crystalMat);
    this.coreCrystal.position.y = 1.65;
    this.coreGroup.add(this.coreCrystal);

    // 5. Outer optical glass dome (with software WebGL transmission guard)
    const glassMat = new THREE.MeshPhysicalMaterial({
      color: 0xdbeafe,
      roughness: 0.08,
      metalness: 0.05,
      transmission: this.isSoftwareGl ? 0 : 0.88,
      transparent: true,
      opacity: this.isSoftwareGl ? 0.32 : 1,
      ior: 1.52,
      thickness: 0.8,
      clearcoat: 1.0,
      depthWrite: false,
    });
    this.coreGlassShell = new THREE.Mesh(new THREE.OctahedronGeometry(1.06, 2), glassMat);
    this.coreGlassShell.position.y = 1.65;
    this.coreGlassShell.renderOrder = 2;
    this.coreGroup.add(this.coreGlassShell);

    // 6. Ollama telemetry halo ring
    const ollamaColor = ollamaReachable ? 0x27c978 : 0xf4b544;
    this.coreOllamaRing = new THREE.Mesh(
      new THREE.TorusGeometry(1.25, 0.032, 12, 48),
      new THREE.MeshStandardMaterial({
        color: ollamaColor,
        emissive: ollamaColor,
        emissiveIntensity: 0.85,
        roughness: 0.25,
        metalness: 0.7,
      })
    );
    this.coreOllamaRing.position.y = 1.65;
    this.coreOllamaRing.rotation.x = Math.PI * 0.36;
    this.coreGroup.add(this.coreOllamaRing);

    // 7. Kilo Code integration ring
    const kiloConfigured = Boolean(this.inputSnapshot.kiloStatus?.configured);
    const kiloColor = kiloConfigured ? 0x5798ff : 0x64748b;
    this.coreKiloRing = new THREE.Mesh(
      new THREE.TorusGeometry(1.42, 0.024, 12, 56),
      new THREE.MeshStandardMaterial({
        color: kiloColor,
        emissive: kiloColor,
        emissiveIntensity: kiloConfigured ? 0.7 : 0.15,
        roughness: 0.3,
        metalness: 0.8,
      })
    );
    this.coreKiloRing.position.y = 1.65;
    this.coreKiloRing.rotation.y = Math.PI * 0.25;
    this.coreKiloRing.rotation.x = -Math.PI * 0.32;
    this.coreGroup.add(this.coreKiloRing);

    // Invisible proxy hit mesh for smooth core raycasting
    this.coreHitMesh = new THREE.Mesh(
      new THREE.CylinderGeometry(1.8, 2.0, 2.8, 12),
      new THREE.MeshBasicMaterial({ visible: false })
    );
    this.coreHitMesh.position.y = 1.4;
    const modelLabel = this.inputSnapshot.activeModel || 'Ollama / Kilo';
    const coreSel: SpatialNodeSelection = {
      kind: 'core',
      id: 'core:kali-engine',
      label: `KALI Runtime Core (${this.inputSnapshot.rootName})`,
      subtitle: `${ollamaReachable ? 'Ollama Connected' : 'Ollama Offline'} · ${
        kiloConfigured ? 'Kilo Configured' : 'Kilo Unconfigured'
      } · Model ${modelLabel}`,
    };
    this.coreHitMesh.userData.selection = coreSel;
    this.coreGroup.add(this.coreHitMesh);

    this.workspaceGroup.add(this.coreGroup);
  }

  private clearWorkspaceClusters(): void {
    const disposeObject = (obj: THREE.Object3D) => {
      obj.traverse((child) => {
        if ((child as THREE.Mesh).isMesh) {
          const m = child as THREE.Mesh;
          m.geometry.dispose();
          if (Array.isArray(m.material)) m.material.forEach((mat) => mat.dispose());
          else m.material?.dispose();
        }
      });
    };

    for (const isl of this.islands) {
      disposeObject(isl.group);
      this.workspaceGroup.remove(isl.group);
      disposeObject(isl.tracerMesh);
      this.workspaceGroup.remove(isl.tracerMesh);
    }
    // Also remove conduit tubes attached directly to workspaceGroup (anything except coreGroup)
    const toRemove = this.workspaceGroup.children.filter((c) => c !== this.coreGroup);
    for (const child of toRemove) {
      disposeObject(child);
      this.workspaceGroup.remove(child);
    }
    this.islands = [];
    this.towers = [];
    this.clickableMeshes = [this.coreHitMesh];
  }

  private rebuildWorkspaceClusters(): void {
    this.clearWorkspaceClusters();
    const palette = getFinishPalette(this.inputSnapshot.finish, this.inputSnapshot.isDark);
    const clusters = buildClusterSpecs(this.inputSnapshot.tree);
    const gitMap = new Map<string, string>();
    for (const entry of this.inputSnapshot.gitStatus.entries) {
      gitMap.set(entry.path, entry.status);
    }

    const radius = clusters.length <= 4 ? 7.8 : 9.4;

    clusters.forEach((cluster, idx) => {
      const angle = (idx / Math.max(1, clusters.length)) * Math.PI * 2 - Math.PI / 2;
      const cx = Math.cos(angle) * radius;
      const cz = Math.sin(angle) * radius;

      const islandGroup = new THREE.Group();
      islandGroup.position.set(cx, 0, cz);
      const liftWeight = 0.65 + (idx % 3) * 0.28;

      const count = Math.max(1, cluster.files.length);
      const cols = Math.min(4, Math.max(2, Math.ceil(Math.sqrt(count))));
      const rows = Math.ceil(count / cols);
      const cell = 0.92;
      const slabW = cols * cell + 1.0;
      const slabD = rows * cell + 1.0;

      // Contact shadow under island
      const islandShadow = new THREE.Mesh(
        new THREE.PlaneGeometry(slabW + 1.3, slabD + 1.3),
        new THREE.MeshBasicMaterial({
          map: this.shadowTexture,
          transparent: true,
          opacity: 0.42,
          depthWrite: false,
        })
      );
      islandShadow.rotation.x = -Math.PI / 2;
      islandShadow.position.y = 0.012;
      islandGroup.add(islandShadow);

      // Part 1: Island lower plinth
      const baseGeo = createRoundedSlabGeometry(slabW + 0.16, slabD + 0.16, 0.22, 0.04);
      const baseMat = new THREE.MeshStandardMaterial({
        color: palette.islandBase,
        roughness: 0.62,
        metalness: 0.28,
        wireframe: palette.wireframe,
      });
      const baseMesh = new THREE.Mesh(baseGeo, baseMat);
      baseMesh.castShadow = !this.isSoftwareGl;
      baseMesh.receiveShadow = !this.isSoftwareGl;
      islandGroup.add(baseMesh);

      // Part 2: Island upper architectural deck
      const deckGeo = createRoundedSlabGeometry(slabW, slabD, 0.18, 0.035);
      const deckMat = new THREE.MeshStandardMaterial({
        color: palette.islandDeck,
        roughness: 0.36,
        metalness: 0.55,
        wireframe: palette.wireframe,
      });
      const deckMesh = new THREE.Mesh(deckGeo, deckMat);
      deckMesh.position.y = 0.22;
      deckMesh.castShadow = !this.isSoftwareGl;
      deckMesh.receiveShadow = !this.isSoftwareGl;
      islandGroup.add(deckMesh);

      // Clickable module hit plate on island rim
      const modHit = new THREE.Mesh(
        new THREE.BoxGeometry(slabW, 0.4, slabD),
        new THREE.MeshBasicMaterial({ visible: false })
      );
      modHit.position.y = 0.2;
      modHit.userData.selection = {
        kind: 'module',
        id: `module:${cluster.path}`,
        label: cluster.name === 'root' ? 'Workspace Root' : cluster.name,
        path: cluster.path,
        moduleName: cluster.name,
        fileCount: cluster.files.length,
        subtitle: `${cluster.files.length} indexed file node(s) in ${cluster.path}`,
      } satisfies SpatialNodeSelection;
      islandGroup.add(modHit);
      this.clickableMeshes.push(modHit);

      // Part 3+: Multi-part file monolith towers seated on deck (y = 0.40)
      cluster.files.forEach((f, fIdx) => {
        const col = fIdx % cols;
        const row = Math.floor(fIdx / cols);
        const fx = (col - (cols - 1) / 2) * cell;
        const fz = (row - (rows - 1) / 2) * cell;

        const heightScale = THREE.MathUtils.clamp(
          0.55 + Math.log10(Math.max(80, f.size)) * 0.48,
          0.75,
          2.65
        );
        const gitSt = gitMap.get(f.path);
        const isActive = this.inputSnapshot.activeTabPath === f.path;
        const baseAccent = gitSt ? 0xf4b544 : isActive ? 0x5798ff : fileAccentHex(f.path);

        const towerGroup = new THREE.Group();
        const baseY = 0.4;
        towerGroup.position.set(fx, baseY, fz);

        // Tower part 1: square mounting collar
        const collarMat = new THREE.MeshStandardMaterial({
          color: palette.metalRing,
          roughness: 0.35,
          metalness: 0.78,
          wireframe: palette.wireframe,
        });
        const collar = new THREE.Mesh(createRoundedSlabGeometry(0.58, 0.58, 0.11, 0.02), collarMat);
        collar.castShadow = !this.isSoftwareGl;
        towerGroup.add(collar);

        // Tower part 2: chamfered monolith column
        const bodyMat = new THREE.MeshStandardMaterial({
          color: this.inputSnapshot.isDark ? 0x1a2438 : 0xdde5f3,
          emissive: isActive ? 0x2563eb : gitSt ? 0xb45309 : 0x000000,
          emissiveIntensity: isActive ? 0.38 : gitSt ? 0.28 : 0,
          roughness: 0.45,
          metalness: 0.38,
          wireframe: palette.wireframe,
        });
        const body = new THREE.Mesh(createRoundedSlabGeometry(0.46, 0.46, heightScale, 0.03), bodyMat);
        body.position.y = 0.11;
        body.castShadow = !this.isSoftwareGl;
        body.receiveShadow = !this.isSoftwareGl;
        towerGroup.add(body);

        // Tower part 3: glowing anodized status crown
        const capMat = new THREE.MeshStandardMaterial({
          color: baseAccent,
          emissive: baseAccent,
          emissiveIntensity: isActive || gitSt ? 0.95 : 0.45,
          roughness: 0.2,
          metalness: 0.5,
        });
        const cap = new THREE.Mesh(createRoundedSlabGeometry(0.5, 0.5, 0.12, 0.025), capMat);
        cap.position.y = 0.11 + heightScale;
        towerGroup.add(cap);

        // Simplified proxy box for fast raycasting
        const hitMesh = new THREE.Mesh(
          new THREE.BoxGeometry(0.64, heightScale + 0.35, 0.64),
          new THREE.MeshBasicMaterial({ visible: false })
        );
        hitMesh.position.y = (heightScale + 0.35) / 2;
        const selection: SpatialNodeSelection = {
          kind: 'file',
          id: `file:${f.path}`,
          label: f.name,
          path: f.path,
          moduleName: cluster.name,
          sizeBytes: f.size,
          gitStatus: gitSt,
          isActiveOpen: isActive,
          subtitle: `${f.path} · ${Math.max(1, Math.round(f.size / 102) / 10)} KB${
            gitSt ? ` · Git [${gitSt}]` : ''
          }${isActive ? ' · Open in Editor' : ''}`,
        };
        hitMesh.userData.selection = selection;
        towerGroup.add(hitMesh);

        islandGroup.add(towerGroup);
        this.clickableMeshes.push(hitMesh);

        this.towers.push({
          group: towerGroup,
          hitMesh,
          capMesh: cap,
          bodyMat,
          capMat,
          baseY,
          islandLiftWeight: liftWeight,
          towerLiftWeight: 0.4 + (fIdx % 4) * 0.22,
          selection,
        });
      });

      // Curved data conduit linking Core -> Island
      const startPt = new THREE.Vector3(Math.cos(angle) * 2.1, 0.58, Math.sin(angle) * 2.1);
      const midPt = new THREE.Vector3(
        Math.cos(angle) * (radius * 0.52),
        1.4 + (idx % 2) * 0.35,
        Math.sin(angle) * (radius * 0.52)
      );
      const endPt = new THREE.Vector3(
        Math.cos(angle) * (radius - slabW * 0.42),
        0.34,
        Math.sin(angle) * (radius - slabD * 0.42)
      );
      const curve = new THREE.CatmullRomCurve3([startPt, midPt, endPt]);
      const conduitGeo = new THREE.TubeGeometry(curve, 24, 0.03, 8, false);
      const hasModified = cluster.files.some((cf) => gitMap.has(cf.path));
      const conduitColor = hasModified ? 0xf4b544 : 0x3478f6;
      const conduitMat = new THREE.MeshStandardMaterial({
        color: conduitColor,
        emissive: conduitColor,
        emissiveIntensity: hasModified ? 0.55 : 0.35,
        roughness: 0.3,
        metalness: 0.7,
      });
      const conduitMesh = new THREE.Mesh(conduitGeo, conduitMat);
      this.workspaceGroup.add(conduitMesh);

      const tracerMesh = new THREE.Mesh(
        new THREE.SphereGeometry(0.085, 10, 10),
        new THREE.MeshBasicMaterial({ color: hasModified ? 0xfde68a : 0x93c5fd })
      );
      this.workspaceGroup.add(tracerMesh);

      this.workspaceGroup.add(islandGroup);
      this.islands.push({
        group: islandGroup,
        baseY: 0,
        liftWeight,
        conduitCurve: curve,
        tracerMesh,
        tracerSpeed: 0.22 + (idx % 3) * 0.06,
        tracerPhase: idx * 0.37,
      });
    });
  }

  public update(next: SpatialSceneInput): void {
    const prev = this.inputSnapshot;
    const structureChanged =
      prev.tree !== next.tree ||
      prev.gitStatus !== next.gitStatus ||
      prev.activeTabPath !== next.activeTabPath ||
      prev.finish !== next.finish ||
      prev.isDark !== next.isDark;

    const coreStatusChanged =
      prev.ollamaStatus?.reachable !== next.ollamaStatus?.reachable ||
      prev.kiloStatus?.configured !== next.kiloStatus?.configured ||
      prev.activeModel !== next.activeModel;

    this.inputSnapshot = next;
    this.explodedTarget = next.exploded;
    this.autoOrbit = next.autoOrbit;
    this.filterQuery = next.filterQuery.trim().toLowerCase();

    if (prev.finish !== next.finish || prev.isDark !== next.isDark) {
      const palette = getFinishPalette(next.finish, next.isDark);
      (this.scene.background as THREE.Color).setHex(palette.sceneBg);
      if (this.scene.fog) {
        (this.scene.fog as THREE.FogExp2).color.setHex(palette.sceneBg);
      }
      this.groundTexture?.dispose();
      this.groundTexture = createArchitecturalGridTexture(
        next.isDark,
        next.finish,
        this.renderer.capabilities.getMaxAnisotropy()
      );
      const gMat = this.groundMesh.material as THREE.MeshStandardMaterial;
      gMat.map = this.groundTexture;
      gMat.needsUpdate = true;
    }

    if (structureChanged || coreStatusChanged) {
      this.buildCoreAssembly();
      this.rebuildWorkspaceClusters();
    }
  }

  public setCameraPreset(preset: CameraPreset): void {
    if (preset === 'overview') {
      this.currentPresetGoal = {
        pos: new THREE.Vector3(14.5, 11.5, 16.5),
        target: new THREE.Vector3(0, 1.2, 0),
      };
    } else if (preset === 'core') {
      this.currentPresetGoal = {
        pos: new THREE.Vector3(4.8, 3.6, 5.4),
        target: new THREE.Vector3(0, 1.5, 0),
      };
    } else if (preset === 'top') {
      this.currentPresetGoal = {
        pos: new THREE.Vector3(0.01, 24.0, 4.2),
        target: new THREE.Vector3(0, 0.5, 0),
      };
    } else if (preset === 'horizon') {
      this.currentPresetGoal = {
        pos: new THREE.Vector3(17.5, 3.4, 11.0),
        target: new THREE.Vector3(0, 1.4, 0),
      };
    }
  }

  private handleResize(): void {
    if (this.disposed) return;
    const width = Math.max(320, this.container.clientWidth);
    const height = Math.max(240, this.container.clientHeight);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(width, height);
  }

  private updatePointerNdc(e: PointerEvent): void {
    const rect = this.renderer.domElement.getBoundingClientRect();
    this.pointerNdc.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
    this.pointerNdc.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
  }

  private onPointerMove = (e: PointerEvent): void => {
    const now = performance.now();
    if (now - this.lastHoverRaycastAt < 45) return;
    this.lastHoverRaycastAt = now;
    this.updatePointerNdc(e);
    this.raycaster.setFromCamera(this.pointerNdc, this.camera);
    const hits = this.raycaster.intersectObjects(this.clickableMeshes, false);
    if (hits.length > 0) {
      const sel = hits[0].object.userData.selection as SpatialNodeSelection | undefined;
      if (sel) {
        this.hoveredId = sel.id;
        this.renderer.domElement.style.cursor = 'pointer';
        this.onHoverNode(sel);
        return;
      }
    }
    if (this.hoveredId !== null) {
      this.hoveredId = null;
      this.renderer.domElement.style.cursor = 'grab';
      this.onHoverNode(null);
    }
  };

  private onClick = (e: MouseEvent): void => {
    const rect = this.renderer.domElement.getBoundingClientRect();
    this.pointerNdc.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
    this.pointerNdc.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
    this.raycaster.setFromCamera(this.pointerNdc, this.camera);
    const hits = this.raycaster.intersectObjects(this.clickableMeshes, false);
    if (hits.length > 0) {
      const sel = hits[0].object.userData.selection as SpatialNodeSelection | undefined;
      if (sel) {
        this.selectedId = sel.id;
        this.onSelectNode(sel);
        return;
      }
    }
    this.selectedId = null;
    this.onSelectNode(null);
  };

  private onContextLost = (e: Event): void => {
    e.preventDefault();
    this.onContextLostChange(true);
  };

  private onContextRestored = (): void => {
    this.onContextLostChange(false);
  };

  private bindEvents(): void {
    const dom = this.renderer.domElement;
    dom.style.cursor = 'grab';
    dom.addEventListener('pointermove', this.onPointerMove);
    dom.addEventListener('click', this.onClick);
    dom.addEventListener('webglcontextlost', this.onContextLost);
    dom.addEventListener('webglcontextrestored', this.onContextRestored);
  }

  private afterDraw(cb: () => void): void {
    const gl = this.renderer.getContext() as WebGL2RenderingContext;
    if (!gl || typeof gl.fenceSync !== 'function') {
      this.frameId = window.setTimeout(cb, 80);
      return;
    }
    const sync = gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE, 0);
    gl.flush();
    const poll = () => {
      if (this.disposed) return;
      const state = sync ? gl.getSyncParameter(sync, gl.SYNC_STATUS) : gl.SIGNALED;
      if (state === gl.UNSIGNALED) {
        this.frameId = window.setTimeout(poll, 5);
      } else {
        if (sync) gl.deleteSync(sync);
        this.frameId = window.setTimeout(cb, 80);
      }
    };
    this.frameId = window.setTimeout(poll, 5);
  }

  private startLoop(): void {
    const tick = () => {
      if (this.disposed) return;
      const delta = Math.min(0.1, this.clock.getDelta());
      const elapsed = this.clock.elapsedTime;

      // Smoothly damp exploded view elevation
      this.explodedCurrent = THREE.MathUtils.damp(this.explodedCurrent, this.explodedTarget, 7.5, delta);

      // Core orbital & neural crystal animation
      if (this.coreCrystal) {
        this.coreCrystal.rotation.y += delta * 0.55;
        this.coreCrystal.rotation.x = Math.sin(elapsed * 0.8) * 0.18;
        this.coreCrystal.position.y = 1.65 + this.explodedCurrent * 1.1;
      }
      if (this.coreGlassShell) {
        this.coreGlassShell.rotation.y -= delta * 0.25;
        this.coreGlassShell.position.y = 1.65 + this.explodedCurrent * 0.85;
      }
      if (this.coreOllamaRing) {
        this.coreOllamaRing.rotation.z += delta * 0.42;
        this.coreOllamaRing.position.y = 1.65 + this.explodedCurrent * 0.55;
      }
      if (this.coreKiloRing) {
        this.coreKiloRing.rotation.z -= delta * 0.34;
        this.coreKiloRing.position.y = 1.65 + this.explodedCurrent * 0.3;
      }

      // Island exploded elevation & conduit pulse tracers
      for (const isl of this.islands) {
        isl.group.position.y = isl.baseY + this.explodedCurrent * isl.liftWeight * 2.2;
        const t = (elapsed * isl.tracerSpeed + isl.tracerPhase) % 1;
        isl.conduitCurve.getPointAt(t, _vecA);
        isl.tracerMesh.position.copy(_vecA);
      }

      // Tower hover/selection/filter elevation & highlight
      for (const tw of this.towers) {
        const isMatched =
          !this.filterQuery ||
          (tw.selection.path || tw.selection.label).toLowerCase().includes(this.filterQuery);
        const isFocus = tw.selection.id === this.selectedId || tw.selection.id === this.hoveredId;
        const targetY =
          tw.baseY +
          this.explodedCurrent * tw.towerLiftWeight * 1.35 +
          (isFocus ? 0.32 : 0) +
          (this.filterQuery && isMatched ? 0.22 : 0);
        tw.group.position.y = THREE.MathUtils.damp(tw.group.position.y, targetY, 9, delta);
        tw.capMat.emissiveIntensity = isFocus
          ? 1.5
          : this.filterQuery && !isMatched
            ? 0.06
            : tw.selection.isActiveOpen || tw.selection.gitStatus
              ? 0.95
              : 0.45;
      }

      // Scripted camera preset glide (damped, stops on arrival)
      if (this.currentPresetGoal) {
        this.camera.position.x = THREE.MathUtils.damp(this.camera.position.x, this.currentPresetGoal.pos.x, 6, delta);
        this.camera.position.y = THREE.MathUtils.damp(this.camera.position.y, this.currentPresetGoal.pos.y, 6, delta);
        this.camera.position.z = THREE.MathUtils.damp(this.camera.position.z, this.currentPresetGoal.pos.z, 6, delta);
        this.controls.target.x = THREE.MathUtils.damp(this.controls.target.x, this.currentPresetGoal.target.x, 6, delta);
        this.controls.target.y = THREE.MathUtils.damp(this.controls.target.y, this.currentPresetGoal.target.y, 6, delta);
        this.controls.target.z = THREE.MathUtils.damp(this.controls.target.z, this.currentPresetGoal.target.z, 6, delta);
        _vecB.copy(this.camera.position).sub(this.currentPresetGoal.pos);
        if (_vecB.lengthSq() < 0.008) {
          this.currentPresetGoal = null;
        }
      }

      this.controls.autoRotate = !this.isSoftwareGl && this.autoOrbit && !this.currentPresetGoal;
      this.controls.autoRotateSpeed = 0.75;
      this.controls.update();

      this.renderer.render(this.scene, this.camera);
      if (this.isSoftwareGl) {
        this.afterDraw(tick);
      } else {
        this.frameId = requestAnimationFrame(tick);
      }
    };

    tick();
  }

  public dispose(): void {
    this.disposed = true;
    cancelAnimationFrame(this.frameId);
    window.clearTimeout(this.frameId);
    this.resizeObserver.disconnect();

    const dom = this.renderer.domElement;
    dom.removeEventListener('pointermove', this.onPointerMove);
    dom.removeEventListener('click', this.onClick);
    dom.removeEventListener('webglcontextlost', this.onContextLost);
    dom.removeEventListener('webglcontextrestored', this.onContextRestored);

    this.clearWorkspaceClusters();
    this.scene.traverse((obj) => {
      if ((obj as THREE.Mesh).isMesh) {
        const m = obj as THREE.Mesh;
        m.geometry.dispose();
        if (Array.isArray(m.material)) m.material.forEach((mat) => mat.dispose());
        else m.material?.dispose();
      }
    });
    this.groundTexture?.dispose();
    this.shadowTexture.dispose();
    this.envTexture?.dispose();
    this.controls.dispose();
    this.renderer.dispose();
    dom.remove();
  }
}
