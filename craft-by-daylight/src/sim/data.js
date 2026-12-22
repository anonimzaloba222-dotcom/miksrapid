// Персонажи, перки и прогрессия.
export const SURVIVORS = [
  { id: 'vera', name: 'Вера', role: 'Архивариус', coat: 0x2f5d62, pants: 0x2a2a35, hair: 0x4a2a18, skin: 0xd8ab8a },
  { id: 'taras', name: 'Тарас', role: 'Механик', coat: 0x8a5a24, pants: 0x34302a, hair: 0x1c1410, skin: 0xc99a76 },
  { id: 'lina', name: 'Лина', role: 'Медсестра', coat: 0x6d2f46, pants: 0x22242c, hair: 0xc8a45a, skin: 0xe6bfa0 },
  { id: 'oleg', name: 'Олег', role: 'Сторож', coat: 0x3d4a30, pants: 0x2c2620, hair: 0x8d8d8d, skin: 0xb98a68 },
];

export const KILLERS = [
  { id: 'butcher', name: 'Мясник', desc: 'Мешок вместо лица и тяжёлый тесак. Ломает преграды быстрее.', speed: 4.6, breakMul: 0.75, stunMul: 1, reach: 1.7, cost: 0 },
  { id: 'knight', name: 'Падший рыцарь', desc: 'Помятые латы, щит и меч. Медленнее, но бьёт дальше и быстрее приходит в себя.', speed: 4.5, breakMul: 1, stunMul: 0.65, reach: 2.1, cost: 600 },
];

export const PERKS = {
  survivor: [
    { id: 'handy', name: 'Золотые руки', desc: 'Ремонт на 12% быстрее.', cost: 0 },
    { id: 'medic', name: 'Полевой лекарь', desc: 'Лечение на 35% быстрее.', cost: 0 },
    { id: 'quiet', name: 'Тихий шаг', desc: 'Следы бега видны вдвое меньше.', cost: 250 },
    { id: 'adrenaline', name: 'Второе дыхание', desc: 'Когда ворота под током: лечит и даёт рывок.', cost: 400 },
    { id: 'slippery', name: 'Скользкий', desc: 'Вырываться из рук маньяка на 30% быстрее.', cost: 350 },
  ],
  killer: [
    { id: 'hearing', name: 'Чуткий слух', desc: 'Видно генераторы, которые чинят.', cost: 0 },
    { id: 'brute', name: 'Тяжёлая рука', desc: 'Ломает преграды и генераторы на 30% быстрее.', cost: 0 },
    { id: 'hunger', name: 'Жажда', desc: 'Быстрее восстанавливается после удара.', cost: 300 },
    { id: 'grip', name: 'Мёртвая хватка', desc: 'Выжившим на 25% труднее вырваться.', cost: 350 },
  ],
};

export function defaultProfile() {
  return {
    xp: 0, embers: 0, matches: 0, wins: 0,
    role: 'survivor', survivor: 'vera', killer: 'butcher',
    owned: ['handy', 'medic', 'hearing', 'brute', 'butcher'],
    perks: { survivor: ['handy'], killer: ['hearing'] },
    difficulty: 'normal',
  };
}
export const levelOf = (xp) => 1 + Math.floor(Math.sqrt(xp / 250));
export const perkSlots = (xp) => (levelOf(xp) >= 4 ? 3 : 2);

export function applyReward(profile, result) {
  const xp = Math.round(result.score);
  profile.xp += xp;
  profile.embers += Math.round(result.score / 5) + (result.won ? 60 : 0);
  profile.matches += 1;
  if (result.won) profile.wins += 1;
  return profile;
}

export function buy(profile, id, cost) {
  if (profile.owned.includes(id) || profile.embers < cost) return false;
  profile.embers -= cost;
  profile.owned.push(id);
  return true;
}
