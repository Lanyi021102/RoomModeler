const categories = {
  floor:'地板', wall:'墙体', column:'柱和隔断', window:'窗组', opening:'门与开口',
  ceiling:'天花和梁', light:'灯具', fixed:'固定装置', furniture:'家具',
};

const families = [
  ['chair', '椅子', /(?:^|_)(?:chair|armchair|stool)(?:_|$)/, /椅(?:子|背|腿|垫|座|坐|$)|凳/],
  ['bunk', '双层床', /(?:^|_)bunk(?:_|$)|^(?:upper|lower)_(?:guard|bedding|pillow)/, /双层床|上下铺|上铺|下铺/],
  ['bed', '床', /^(?:bed|mattress|pillow|quilt|blanket)(?:_|$)/, /床|枕垫/],
  ['desk', '书桌', /^(?:desk|hutch)(?:_|$)/, /书桌|写字台/],
  ['table', '桌子', /(?:^|_)table(?:_|$)/, /桌/],
  ['cabinet', '柜子', /(?:^|_)(?:wardrobe|cabinet|bookcase)(?:_|$)/, /衣柜|书柜|储物柜/],
  ['sofa', '沙发', /(?:^|_)(?:sofa|couch|bench)(?:_|$)/, /沙发|卡座/],
  ['monitor', '显示器', /(?:^|_)monitor(?:_|$)/, /显示器/],
];

const itemTag = / \[([A-Za-z0-9_-]+)\]/;
const nameWithoutTag = (name) => name.replace(itemTag, '');

function furnitureIdentity(component) {
  const legacy = component.label.split(' · ');
  if (!component.id && legacy.length > 1) return [legacy[0], legacy[0]];
  const slug = (component.id || '').toLowerCase().replaceAll('-', '_');
  const family = families.find(([, , pattern]) => pattern.test(slug))
    || families.find(([, , , pattern]) => pattern.test(component.label));
  if (!family) return [component.key, component.label];
  const [key, label] = family;
  const instance = slug.match(/(?:^|_)(?:chair|stool|bunk|bed|desk|table|wardrobe|cabinet|bookcase|sofa|bench|monitor)_([0-9]+|[a-z])(?:_|$)/)?.[1]
    || component.label.match(/(?:椅|凳|桌|床|柜|沙发|卡座|显示器)\s*([0-9]+|[A-Z])(?:\b|$)/)?.[1]?.toLowerCase();
  const separateWhole = !instance && /^(office_chair|wood_armchair|chair|bench|table)$/.test(component.shape || '')
    && /(?:^|_)(left|right|front|back|near|far)$/.test(slug);
  if (separateWhole) return [component.key, component.label];
  return [instance ? `${key}-${instance}` : key, instance ? `${label} ${instance.toUpperCase()}` : label];
}

function makeNode(key, label, category, children, target) {
  return {key, label, category, children, targets:target ? [target] : children.flatMap((child)=>child.targets)};
}

export function buildOutliner(groups, plan = []) {
  const plans = new Map(plan.map((item)=>[item.id, item]));
  if (!groups || !Object.keys(groups).length) {
    groups = {};
    for (const item of plan) (groups[categories[item.category] || item.category] ??= []).push(`${item.label} [${item.id}]`);
  }
  const sections = Object.entries(groups).map(([rawTitle, names])=>{
    const title = rawTitle.replace(/^\d+\s*/, '').split(' · ')[0];
    const furniture = title === '家具';
    const components = new Map();
    for (const name of names) {
      const id = name.match(itemTag)?.[1];
      const item = plans.get(id);
      const key = id ? `item:${id}` : `item:${name}`;
      if (!components.has(key)) {
        const label = item?.label || name.split(itemTag)[0].split(' / ')[0];
        components.set(key, {key, label, id, shape:item?.shape, names:[]});
      }
      components.get(key).names.push(name);
    }
    const componentNode = (component) => {
      const parts = component.names.map((name)=>makeNode(`part:${name}`,
        name.split(' / ').slice(1).join(' / ') || nameWithoutTag(name), title, [], {name}));
      return makeNode(component.key, component.label, title, parts.length > 1 ? parts : [],
        {id:component.id, names:component.names});
    };
    let children;
    if (furniture) {
      const assets = new Map();
      for (const component of components.values()) {
        const [key, label] = furnitureIdentity(component);
        if (!assets.has(key)) assets.set(key, {label, children:[]});
        const node = componentNode(component);
        if (!component.id && component.label.includes(' · ')) node.label = component.label.split(' · ').slice(1).join(' · ');
        assets.get(key).children.push(node);
      }
      children = Array.from(assets, ([key, asset])=>{
        if (asset.children.length === 1) return asset.children[0];
        return makeNode(`asset:${key}`, asset.label, title, asset.children);
      });
    } else {
      children = Array.from(components.values(), componentNode);
    }
    return {key:rawTitle, title, children};
  });
  const nodes = new Map();
  function visit(node) {
    nodes.set(node.key, node);
    node.children.forEach(visit);
  }
  sections.forEach((section)=>section.children.forEach(visit));
  return {sections, nodes};
}
