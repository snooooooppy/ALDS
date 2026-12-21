export function CommercialWorkbench() {
  return (
    <>
      <header>
        <div className="bar">
          <strong>AL</strong>
          <b>ALDS</b>
          <span>商业化物流</span>
          <a href="/">返回应用门户</a>
        </div>
      </header>
      <main>
        <section>
          <small>Commercial Logistics</small>
          <h1>商业化物流智能助手</h1>
          <p>订单导入、拼车测算和运费比价暂未开放。</p>
        </section>
        <figure>
          <figcaption>同省跨市拼车示意</figcaption>
          <ol>
            <li>发货仓</li>
            <li>第一站</li>
            <li>第二站</li>
            <li>第三站</li>
          </ol>
          <p>按完整外箱录入。每车最多停靠三个收货点，同一收货点的多张订单只计一站。</p>
        </figure>
      </main>
    </>
  );
}
