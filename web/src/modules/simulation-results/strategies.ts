import type { SimulationParameters } from '@/services/api';

export const strategies = {
  boxes: { name: '箱数优先', hint: '每家供应商先选箱数较少、装载率较高的组合，再按整票运费比价。' },
  cost: {
    name: '成本优先',
    hint: '在通过当前校验的候选组合中选整票运费最低的方案，同价时优先少用箱。',
  },
  balanced: {
    name: '综合最优',
    hint: '兼顾低运费、少用箱和高装载率。各温区按运费 × 箱数 ÷ 有效容积装载率评分，整票分数越低越优。评分不影响运费。',
  },
} satisfies Record<SimulationParameters['strategy'], { name: string; hint: string }>;
