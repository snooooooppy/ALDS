type PagePlaceholderProps = {
  title: string;
  description: string;
};

export function PagePlaceholder({ title, description }: PagePlaceholderProps) {
  return (
    <section className="page">
      <header className="page__header">
        <h1 className="page__title">{title}</h1>
        <p className="page__description">{description}</p>
      </header>
      <div className="card page__body">
        <p className="page__hint">批次 01 工程骨架：业务模块将在后续批次接入。</p>
      </div>
    </section>
  );
}
