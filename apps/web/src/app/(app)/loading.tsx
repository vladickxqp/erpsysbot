/** Shown at once while a section's data loads: the page's rough shape instead of a frozen screen. */
export default function Loading() {
  const bar = "rounded-full bg-white/[0.06] motion-safe:animate-pulse";
  return (
    <div className="space-y-5" aria-busy="true">
      <div className="flex flex-col gap-2.5">
        <span className={`h-3 w-32 ${bar}`} />
        <span className={`h-7 w-56 ${bar}`} />
      </div>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="card flex items-center gap-3 px-4 py-3.5">
            <span className={`size-2.5 ${bar}`} />
            <span className={`h-3 flex-1 ${bar}`} />
          </div>
        ))}
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="card flex flex-col gap-5 p-6 sm:p-7 lg:col-span-2">
          <span className={`h-3 w-24 ${bar}`} />
          <span className={`h-10 w-48 ${bar}`} />
          <span className="h-[120px] rounded-[14px] bg-white/[0.03] motion-safe:animate-pulse" />
        </div>
        <div className="card flex flex-col gap-4 p-6 sm:p-7">
          <span className={`h-3 w-28 ${bar}`} />
          <span className={`h-12 w-24 ${bar}`} />
          <span className={`h-3 w-full ${bar}`} />
          <span className={`h-3 w-2/3 ${bar}`} />
        </div>
      </div>
    </div>
  );
}
