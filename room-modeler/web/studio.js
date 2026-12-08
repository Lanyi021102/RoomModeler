import { Box3, Vector3 } from 'three';

const up = new Vector3(0, 1, 0);
const point = ([x, y, z]) => new Vector3(x, z, -y);

export function stageCamera(reference, items, bounds) {
  const forward = reference?.eye && reference?.target
    ? point(reference.target).sub(point(reference.eye)) : new Vector3(0, 0, -1);
  forward.y = 0;
  if (Math.abs(forward.x) < Math.abs(forward.z) * .12) forward.x = 0;
  if (Math.abs(forward.z) < Math.abs(forward.x) * .12) forward.z = 0;
  if (forward.lengthSq() < 1e-6) forward.set(0, 0, -1);
  forward.normalize();
  const right = forward.clone().cross(up);
  const direction = right.multiplyScalar(.96).addScaledVector(forward, -1.43).addScaledVector(up, 1.44).normalize();

  const center = bounds.getCenter(new Vector3());
  const floor = items.reduce((largest, item) => item.category === 'floor'
    && (!largest || item.size[0] * item.size[1] > largest.size[0] * largest.size[1]) ? item : largest, null);
  if (floor) center.copy(point(floor.center));
  const window = items.reduce((largest, item) => item.category === 'window'
    && (!largest || item.size[0] * item.size[2] > largest.size[0] * largest.size[2]) ? item : largest, null);
  const light = window ? point(window.center).sub(center).setY(0) : new Vector3();
  if (light.lengthSq() < 1e-6) light.copy(forward).multiplyScalar(-1);
  light.normalize().add(new Vector3(-.22, 1.14, .15)).normalize();
  return { forward, direction, center, light };
}

export function cutawayKind(mesh, node, item, {forward, center}) {
  const category = item?.category ?? node.userData.category ?? node.userData['分类'] ?? '';
  if (/ceiling|天花|吊顶斜肋/.test(category)) return 'ceiling';
  if (!/^(wall|\d*\s*墙体)/.test(category)) return '';
  let position, along;
  if (item) {
    position = point(item.center);
    const yaw = item.yaw * Math.PI / 180;
    along = new Vector3(Math.cos(yaw), 0, -Math.sin(yaw));
  } else {
    const box = new Box3().setFromObject(mesh);
    position = box.getCenter(new Vector3());
    const size = box.getSize(new Vector3());
    along = size.x >= size.z ? new Vector3(1, 0, 0) : new Vector3(0, 0, 1);
  }
  if (Math.abs(along.dot(forward)) > .7 || position.sub(center).dot(forward) < -.4) return 'wall';
  return '';
}

export function projectedFrame(objects, camera) {
  const bounds = new Box3();
  const corner = new Vector3();
  for (const object of objects) {
    const geometry = object.geometry;
    if (!geometry.boundingBox) geometry.computeBoundingBox();
    const { min, max } = geometry.boundingBox;
    for (const x of [min.x, max.x]) for (const y of [min.y, max.y]) for (const z of [min.z, max.z]) {
      corner.set(x, y, z).applyMatrix4(object.matrixWorld).applyMatrix4(camera.matrixWorldInverse);
      bounds.expandByPoint(corner);
    }
  }
  return bounds;
}
