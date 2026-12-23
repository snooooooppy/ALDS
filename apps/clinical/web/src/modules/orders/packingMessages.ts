// Illustrative solver operations only. Never report a synthetic pass, quote or chosen box.
export const packingMessages = [
  '按温区拆分商品行，建立独立装箱组',
  '核对温区边界，筛选兼容的保温箱',
  '映射商品尺寸，生成三维包围盒',
  '按可用内径筛选候选箱型',
  '计算单件体积，估算最少用箱数',
  '对齐长宽高坐标，枚举可用朝向',
  '按底面积排序，生成首层排布',
  '对比横放与纵放的单层容量',
  '沿箱壁排列长边，测量边角余量',
  '以最大件为锚点，搜索剩余空间',
  '扫描箱底网格，定位可用落点',
  '投影货物轮廓，检索相交区域',
  '执行三轴碰撞检测，排查空间重叠',
  '校验箱体边界，过滤越界坐标',
  '计算接触面积，核对底层支撑率',
  '分析层间受力，校验堆叠承重约束',
  '投影重心位置，对照底部支撑面',
  '测量相邻高度差，寻找平整叠放面',
  '沿高度轴扫描，核对封箱净空',
  '合并相邻空隙，刷新可用空间',
  '尝试错层拼放，比较顶部空隙',
  '旋转候选货物，重算相邻间距',
  '搜索相邻落点，压缩层内空隙',
  '交换两件货物，比较空间利用率',
  '尝试小件补位，评估边角填充率',
  '枚举混装顺序，比较各层占用高度',
  '回溯上一层排布，重选装载方向',
  '对比并排与叠放的箱内占用率',
  '汇总各层体积，估算剩余容量',
  '校验摆放坐标，复核装箱件数',
  '切换候选箱型，重算可用层数',
  '尝试缩小箱型，复核三轴余量',
  '对比单箱与拆箱方案的空间损耗',
  '调整分箱边界，平衡各箱装载率',
  '检索同温区余量，评估合箱可行性',
  '重排尾箱货物，尝试减少用箱数',
  '对比不同箱型组合的总空置体积',
  '计算各箱装载率，定位容量瓶颈',
  '按箱型与数量归并等价组合',
  '估算费用下界，筛选待比价方案',
  '按始发地与目的地匹配报价线路',
  '交叉核对承运商、温区与箱型',
  '按候选箱型检索合同计价规则',
  '定位运价阶梯，核对计费区间',
  '对照阶梯运价，计算增减一箱的差额',
  '汇总各温区分项报价，试算整票运费',
  '固定装箱组合，横向比对承运商报价',
  '比较合箱与拆箱后的整票成本',
  '按整票运费排序，复核候选方案约束',
  '对比可行布局，搜索更低费用组合',
];

export function* messageStream(): Generator<string, never> {
  let recent: string[] = [];
  while (true) {
    const deck = [...packingMessages];
    for (let i = deck.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [deck[i], deck[j]] = [deck[j], deck[i]];
    }
    // Avoid repeats in the visible window when crossing a deck boundary.
    for (let i = 0; i < 4; i++) {
      if (recent.includes(deck[i])) {
        const j = deck.findIndex((text, k) => k >= 4 && !recent.includes(text));
        [deck[i], deck[j]] = [deck[j], deck[i]];
      }
    }
    recent = deck.slice(-4);
    yield* deck;
  }
}
