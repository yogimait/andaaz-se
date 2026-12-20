import { AppShell } from "@/components/AppShell";
import { SampleCards } from "@/components/SampleCards";
import { VideoUploader } from "@/components/VideoUploader";

export default function HomePage() {
  return (
    <AppShell activeNav="upload">
      <div className="max-w-5xl mx-auto flex flex-col gap-section">
        {/* Hero Header */}
        <header className="flex flex-col gap-gutter-md">
          <div className="flex flex-wrap items-center gap-gutter-sm">
            <span className="font-mono text-label-sm px-gutter-sm py-gutter-xs rounded-full bg-surface-variant text-on-surface-variant">
              HINGLISH VIDEO → METRIC RECIPE
            </span>
          </div>
          <h1 className="font-headline text-display-lg-mobile lg:text-display-lg text-on-surface text-balance max-w-3xl">
            Turn Hinglish cooking videos into metric, visual recipes.
          </h1>
          <p className="text-body-lg text-on-surface-variant text-pretty max-w-2xl">
            Upload any home-cooking clip. Andaaz Se listens to the cook, watches
            the key moments, and turns vague cues like “thoda sa” into exact
            metric quantities and timestamped checkpoints.
          </p>
        </header>

        {/* Primary Workspace Grid: Dropzone + Instant Samples */}
        <section className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start">
          <VideoUploader />
          <SampleCards />
        </section>
      </div>
    </AppShell>
  );
}
