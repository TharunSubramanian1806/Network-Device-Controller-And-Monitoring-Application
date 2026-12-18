import { Pagination } from "react-bootstrap";

function getPageItems(currentPage, totalPages) {
  if (totalPages <= 7) {
    return Array.from({ length: totalPages }, (_, i) => i + 1);
  }
  const items = [1];
  const start = Math.max(2, currentPage - 1);
  const end = Math.min(totalPages - 1, currentPage + 1);

  if (start > 2) items.push("ellipsis-start");
  for (let p = start; p <= end; p += 1) {
    items.push(p);
  }
  if (end < totalPages - 1) items.push("ellipsis-end");
  items.push(totalPages);
  return items;
}

export default function PaginationBar({
  currentPage,
  totalItems,
  pageSize = 10,
  onPageChange,
}) {
  if (!totalItems || totalItems <= 0) {
    return null;
  }

  const totalPages = Math.max(1, Math.ceil(totalItems / pageSize));
  const safePage = Math.min(Math.max(1, currentPage), totalPages);
  const startIdx = (safePage - 1) * pageSize + 1;
  const endIdx = Math.min(totalItems, safePage * pageSize);
  const pageItems = getPageItems(safePage, totalPages);

  return (
    <div
      className="px-3 py-3 border-top d-flex flex-wrap align-items-center justify-content-between gap-2"
      style={{ borderColor: "var(--wlc-border)" }}
    >
      <div className="small fw-medium" style={{ color: "var(--wlc-secondary-text)" }}>
        Showing <strong style={{ color: "var(--wlc-heading)" }}>{startIdx}</strong>–
        <strong style={{ color: "var(--wlc-heading)" }}>{endIdx}</strong> of{" "}
        <strong style={{ color: "var(--wlc-heading)" }}>{totalItems}</strong> records
        <span className="ms-2">(Page {safePage} of {totalPages})</span>
      </div>

      <Pagination size="sm" className="mb-0 flex-wrap">
        <Pagination.Prev
          disabled={safePage <= 1}
          onClick={() => onPageChange(safePage - 1)}
          aria-label="Previous Page"
          title="Previous Page"
        >
          <i className="bi bi-chevron-left" aria-hidden="true" />
        </Pagination.Prev>

        {pageItems.map((item) =>
          typeof item === "string" ? (
            <Pagination.Ellipsis key={item} disabled />
          ) : (
            <Pagination.Item
              key={item}
              active={item === safePage}
              onClick={() => onPageChange(item)}
            >
              {item}
            </Pagination.Item>
          )
        )}

        <Pagination.Next
          disabled={safePage >= totalPages}
          onClick={() => onPageChange(safePage + 1)}
          aria-label="Next Page"
          title="Next Page"
        >
          <i className="bi bi-chevron-right" aria-hidden="true" />
        </Pagination.Next>
      </Pagination>
    </div>
  );
}
