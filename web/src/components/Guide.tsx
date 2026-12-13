import { useEffect, useRef } from "react";
import Icon from "./Icon";

export interface GuideContext {
  ready: boolean;
  readyCount: number;
  requiredCount: number;
  hasBatch: boolean;
  released: boolean;
}

export default function Guide({
  open,
  onClose,
  onStart,
  onTour,
  context,
}: {
  open: boolean;
  onClose: () => void;
  onStart: (step: number) => void;
  onTour: () => void;
  context: GuideContext;
}) {
  const closeRef = useRef<HTMLButtonElement>(null);
  const drawerRef = useRef<HTMLElement>(null);

  useEffect(() => {
    if (!open) return;
    const previouslyFocused = document.activeElement as HTMLElement | null;
    closeRef.current?.focus();
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") {
        onClose();
        return;
      }
      if (event.key !== "Tab" || !drawerRef.current) return;
      const focusables = Array.from(
        drawerRef.current.querySelectorAll<HTMLElement>(
          'a[href], button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])',
        ),
      ).filter((element) => element.offsetParent !== null);
      if (!focusables.length) return;
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = previousOverflow;
      const fallback = document.querySelector<HTMLElement>(
        '[data-tour="guide-button"]',
      );
      const target =
        previouslyFocused &&
        previouslyFocused !== document.body &&
        previouslyFocused.isConnected
          ? previouslyFocused
          : fallback;
      target?.focus();
    };
    // The guide mounts once per open; re-running would steal focus.
  }, [open]);

  if (!open) return null;

  const next = !context.ready
    ? {
        step: 1,
        label: "先去准备资料",
        text: `还差 ${context.requiredCount - context.readyCount} 项资料。先把订单和配套资料传齐，再看一眼上传时的提醒。`,
      }
    : !context.hasBatch
      ? {
          step: 2,
          label: "去设置参数",
          text: "资料齐了。填出发城市和装箱折扣，然后点「运行模拟」。",
        }
      : context.released
        ? {
            step: 4,
            label: "去导出预约单",
            text: "这批结果已经放行，可以导出结果和预约单。",
          }
        : {
            step: 3,
            label: "继续处理订单",
            text: "这批结果还没放行。先把每张订单的方案确认好，再放行。",
          };

  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <aside
        ref={drawerRef}
        className="drawer guide-drawer"
        role="dialog"
        aria-modal="true"
        aria-labelledby="guide-title"
        onClick={(event) => event.stopPropagation()}
      >
        <header className="drawer-head">
          <div>
            <p className="eyebrow">ALDS · 新手指南</p>
            <h2 id="guide-title">新手指南</h2>
          </div>
          <div className="drawer-head-actions">
            <button className="btn btn--secondary btn--sm" onClick={onTour}>
              开始交互导览
            </button>
            <button ref={closeRef} className="btn btn--ghost btn--sm" onClick={onClose}>
              <Icon name="close" size={15} />
              关闭
            </button>
          </div>
        </header>

        <div className="drawer-body">
          <section className="guide-intro">
            <h3>这个工具帮你做什么</h3>
            <p>
              帮你把一次药品发货前的事算清楚：用什么箱子、装多少、哪家供应商更便宜，最后生成预约单。每一步都能查到是谁、什么时候、改了什么。
            </p>
            <ul className="guide-roles">
              <li>
                <strong>业务员</strong>：传订单和报价，跑计算，逐张订单调整，放行和导出。
              </li>
              <li>
                <strong>管理员</strong>：管账号、查操作记录，也可以做业务。
              </li>
            </ul>
            <p className="guide-note">
              两个人同时改同一张订单，只有一个人能保存成功，另一个人会收到提示。每张订单的金额、改动和放行，都能查到人和时间。
            </p>
          </section>

          <section className="drawer-section">
            <h3>一次发货怎么走</h3>
            <ol className="guide-flow">
              <li>
                <span className="guide-flow-no">01</span>
                <div>
                  <h4>数据准备</h4>
                  <p>先传这次要发货的订单，再检查报价和基础资料。</p>
                  <p className="guide-done">
                    做到这样就完成：资料齐全；上传时的提醒看一遍，确认没问题。
                  </p>
                </div>
              </li>
              <li>
                <span className="guide-flow-no">02</span>
                <div>
                  <h4>参数设置</h4>
                  <p>选择参与比价的供应商，填装箱折扣和出发城市，点「运行模拟」。</p>
                  <p className="guide-done">
                    做到这样就完成：系统算出结果，并把这次用到的数据存好。
                  </p>
                </div>
              </li>
              <li>
                <span className="guide-flow-no">03</span>
                <div>
                  <h4>模拟结果</h4>
                  <p>
                    一张一张看订单：用哪家供应商、多少箱、多少钱。点「查看方案」换供应商、改箱数；系统方案不适用时，用「手动指定」直接填，并写原因保存；手动方案会立即生效，整批放行仍在第四步。
                  </p>
                  <p className="guide-done">
                    做到这样就完成：每张订单都选好了方案，红色错误都处理完。
                  </p>
                </div>
              </li>
              <li>
                <span className="guide-flow-no">04</span>
                <div>
                  <h4>校验与导出</h4>
                  <p>检查异常，全部没问题后放行，导出结果和预约单。</p>
                  <p className="guide-done">
                    做到这样就完成：已经放行；预约单只能从放行后的结果导出。
                  </p>
                </div>
              </li>
            </ol>
          </section>

          <section className="drawer-section">
            <h3>这些资料怎么算填对了</h3>
            <p className="guide-note">
              每行显示的版本、行数和上传提醒，是检查资料有没有传对的入口；红色错误会在计算结果里列出来。
            </p>
            <dl className="guide-data">
              <div>
                <dt>订单</dt>
                <dd>
                  用 35 列的订单模板。一张订单由方案编号、中心编号和收货 SAP 编号确定。一行只能填一个温度范围。
                </dd>
              </div>
              <div>
                <dt>供应商报价</dt>
                <dd>
                  可以同时选多家的报价。价格要能对上：哪家供应商、什么温度范围、多大体积、从哪出发、送到哪。
                </dd>
              </div>
              <div>
                <dt>箱型规格</dt>
                <dd>
                  填箱子的内尺寸、标称容量和是哪家供应商的。箱子必须在这个温度范围允许的清单里。
                </dd>
              </div>
              <div>
                <dt>产品体积</dt>
                <dd>
                  按产品最小包装的外包装尺寸重新算，不用手填。订单里的单位空着就沿用产品资料；填了不一样的单位，会直接报错。
                </dd>
              </div>
              <div>
                <dt>适配矩阵</dt>
                <dd>说明哪个产品能装进哪种箱子。每个温度范围最多 5 箱、最多两种箱子。</dd>
              </div>
              <div>
                <dt>参考数据</dt>
                <dd>
                  城市、温度范围、允许的箱子、体积档。第一次传好，之后跟着每次计算一起保存。
                </dd>
              </div>
              <div>
                <dt>装箱适配</dt>
                <dd>
                  只使用供应商书面确认过的混装组合。没有确认过的组合会进入复核，不会偷偷拼箱。
                </dd>
              </div>
              <div>
                <dt>上传提醒</dt>
                <dd>
                  不会挡住流程的提醒，会显示在对应资料下面；红色错误会在计算结果里列出来。
                </dd>
              </div>
            </dl>
            <p className="guide-note guide-after">
              每传一次，系统会存一份新记录。以后换文件，只影响下一次计算；已经算过的结果不会变。
            </p>
          </section>

          <section className="drawer-section">
            <h3>几条硬规则</h3>
            <ul className="guide-rules">
              <li>不同温度范围的货不能装一个箱子；一张订单里有多个温度范围，会拆成几组分别算。</li>
              <li>一张订单只能选一家供应商。「箱数最少」和「总价最低」不是同一家时，要你自己选。</li>
              <li>同一张订单的收货城市、地址、到货日期必须一致。</li>
              <li>补价格只解决「没有报价」；如果箱子本身装不下或不合规，要重新算，不能靠补价格绕过。</li>
              <li>手动改方案、改箱、补价和放行，都会记进操作记录；补价和放行必须写原因。</li>
              <li>手动改动只影响这次实际执行的方案，不改系统算出来的比价基准。</li>
              <li>金额是一段一段算的：每段先精确到分，再把各段加起来。</li>
              <li>一张订单里只要有一行温度、SAP 编号或单位出错，整张订单就不能预约。</li>
              <li>预约单只能用已经放行的结果生成；同一份结果反复导出，内容完全一样。</li>
              <li>以后换报价、重启系统或重新导出，之前的计算结果仍然按当时的数据复核。</li>
            </ul>
          </section>

          <section className="drawer-section">
            <h3>几个词的意思</h3>
            <dl className="guide-terms">
              <div>
                <dt>票</dt>
                <dd>一次收货，也就是一张订单。</dd>
              </div>
              <div>
                <dt>温区</dt>
                <dd>
                  药品要求的温度范围，比如 2~8℃、零下 25 到零下 15℃。不同温度不能装一个箱子。
                </dd>
              </div>
              <div>
                <dt>α</dt>
                <dd>
                  装箱折扣。箱子按 80% 的容量来算，α 就是 0.80；可用容积 = 箱内体积 × α。
                </dd>
              </div>
              <div>
                <dt>发运单元</dt>
                <dd>同一张订单、同一个温度范围的一组货。</dd>
              </div>
              <div>
                <dt>批次</dt>
                <dd>一次计算。</dd>
              </div>
              <div>
                <dt>修订</dt>
                <dd>一次保存下来的结果。改一次，存一份新的，旧的不会变。</dd>
              </div>
              <div>
                <dt>方案</dt>
                <dd>某家供应商给整张订单的报价和装箱方式。</dd>
              </div>
            </dl>
            <p className="guide-note guide-boundary">
              目前不做的事：报价有效期、币种、税费只记录下来，不参与筛选；计算规则要改，需要单独验收。
            </p>
          </section>

          <section className="drawer-section">
            <div className="guide-next">
              <div>
                <h3>接下来做什么</h3>
                <p>{next.text}</p>
              </div>
              <div className="guide-next-actions">
                <button className="btn btn--secondary" onClick={onTour}>
                  开始交互导览
                </button>
                <button className="btn btn--primary" onClick={() => onStart(next.step)}>
                  {next.label}
                  <Icon name="arrow" size={15} />
                </button>
              </div>
            </div>
          </section>
        </div>
      </aside>
    </div>
  );
}
