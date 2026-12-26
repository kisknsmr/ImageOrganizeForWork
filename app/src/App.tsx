import './App.css'
import { useEffect, useRef } from 'react'
import { HashRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { BackendGate } from './components/BackendGate'
import { GlobalPreviewDock } from './components/GlobalPreviewDock'
import { JobProgressDock } from './components/JobProgressDock'
import { PhotoPreviewProvider } from './components/PhotoPreviewContext'
import { usePhotoPreview } from './components/photoPreviewStore'
import { useAutoScan } from './components/useAutoScan'
import { Sidebar } from './components/Sidebar'
import { ToastProvider } from './components/Toast'
import { Topbar } from './components/Topbar'
import { TriageHistoryProvider } from './components/TriageHistoryContext'
import { ViewTabs } from './components/ViewTabs'
import { AiOrganizePage } from './pages/AiOrganizePage'
import { BlurryPage } from './pages/BlurryPage'
import { BulkMovePage } from './pages/BulkMovePage'
import { CategoryReviewPage } from './pages/CategoryReviewPage'
import { CleanupPage } from './pages/CleanupPage'
import { DuplicatesPage } from './pages/DuplicatesPage'
import { EmptyFoldersPage } from './pages/EmptyFoldersPage'
import { GalleryPage } from './pages/GalleryPage'
import { HomePage } from './pages/HomePage'
import { ManualSortPage } from './pages/ManualSortPage'
import { PeoplePage } from './pages/PeoplePage'
import { PreprocessPage } from './pages/PreprocessPage'
import { SettingsPage } from './pages/SettingsPage'
import { SimilarPage } from './pages/SimilarPage'
import { TinyFilesPage } from './pages/TinyFilesPage'
import { TrashPage } from './pages/TrashPage'
import { TriagePage } from './pages/TriagePage'

function AnimatedRoutes() {
  const location = useLocation()
  return (
    <div className="page-transition" key={location.pathname}>
      <Routes location={location}>
        <Route path="/" element={<Navigate to="/import" replace />} />
        <Route path="/import" element={<HomePage />} />
        <Route path="/preprocess" element={<PreprocessPage />} />
        <Route path="/ai-organize" element={<AiOrganizePage />} />
        <Route path="/ai-review" element={<CategoryReviewPage />} />
        <Route path="/bulk-move" element={<BulkMovePage />} />
        <Route path="/people" element={<PeoplePage />} />
        <Route path="/triage" element={<TriagePage />} />
        <Route path="/gallery" element={<GalleryPage />} />
        <Route path="/cleanup" element={<CleanupPage />} />
        <Route path="/similar" element={<SimilarPage />} />
        <Route path="/duplicates" element={<DuplicatesPage />} />
        <Route path="/blurry" element={<BlurryPage />} />
        <Route path="/tiny" element={<TinyFilesPage />} />
        <Route path="/empty-folders" element={<EmptyFoldersPage />} />
        <Route path="/manual" element={<ManualSortPage />} />
        <Route path="/trash" element={<TrashPage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="*" element={<Navigate to="/import" replace />} />
      </Routes>
    </div>
  )
}

/**
 * 本文スクロール領域。ページ遷移時にスクロール位置を先頭へ戻す。
 */
function ContentRegion() {
  const location = useLocation()
  const ref = useRef<HTMLElement>(null)

  useEffect(() => {
    ref.current?.scrollTo({ top: 0 })
  }, [location.pathname])

  return (
    <main className="content" id="main-content" ref={ref}>
      <ViewTabs />
      <AnimatedRoutes />
    </main>
  )
}

function AppShell() {
  useAutoScan()
  const { isOpen } = usePhotoPreview()
  return (
    <div className={`app-shell ${isOpen ? 'with-inspector' : ''}`}>
      <Sidebar />
      <ContentRegion />
      <GlobalPreviewDock />
    </div>
  )
}

function App() {
  return (
    <HashRouter>
      <ToastProvider>
        <BackendGate>
          <TriageHistoryProvider>
            <PhotoPreviewProvider>
              <div className="app-frame">
                <Topbar />
                <AppShell />
                <JobProgressDock />
              </div>
            </PhotoPreviewProvider>
          </TriageHistoryProvider>
        </BackendGate>
      </ToastProvider>
    </HashRouter>
  )
}

export default App
