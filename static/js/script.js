
"use strict";

/* =========================================================
   EXAMSCOPE — INTERACTIVE EXPERIENCE ENGINE
   Responsive UI / Motion Design / Smart Upload Management
   ========================================================= */

document.addEventListener("DOMContentLoaded", () => {

    const $ = (selector, parent = document) =>
        parent.querySelector(selector);

    const $$ = (selector, parent = document) =>
        Array.from(parent.querySelectorAll(selector));

    const root = document.documentElement;

    const reducedMotion = window.matchMedia(
        "(prefers-reduced-motion: reduce)"
    );

    const desktopPointer = window.matchMedia(
        "(hover: hover) and (pointer: fine)"
    );

    const MB = 1024 * 1024;

    const MAX_FILE_SIZE = 30 * MB;

    const MAX_TOTAL_SIZE = 60 * MB;

    const MAX_QUESTION_FILES = 20;


    /* ==================== THEME ENGINE ==================== */

    const themeToggle = $("#themeToggle");

    function getSavedTheme() {

        try {

            return localStorage.getItem(
                "examscope-theme"
            );

        } catch {

            return null;

        }

    }

    function saveTheme(theme) {

        try {

            localStorage.setItem(
                "examscope-theme",
                theme
            );

        } catch {

            // Theme remains functional even
            // when browser storage is unavailable.

        }

    }

    function applyTheme(theme) {

        const selectedTheme =
            theme === "light"
                ? "light"
                : "dark";

        root.dataset.theme = selectedTheme;

        const metaTheme = $(
            'meta[name="theme-color"]'
        );

        if (metaTheme) {

            metaTheme.content =
                selectedTheme === "light"
                    ? "#f6f5f1"
                    : "#090b10";

        }

        if (themeToggle) {

            const label =
                selectedTheme === "dark"
                    ? "Switch to light mode"
                    : "Switch to dark mode";

            themeToggle.setAttribute(
                "aria-label",
                label
            );

            themeToggle.title = label;

        }

        saveTheme(selectedTheme);

    }

    applyTheme(
        getSavedTheme() || "dark"
    );

    themeToggle?.addEventListener(
        "click",
        () => {

            const nextTheme =
                root.dataset.theme === "dark"
                    ? "light"
                    : "dark";

            if (
                document.startViewTransition
                && !reducedMotion.matches
            ) {

                document.startViewTransition(
                    () => applyTheme(nextTheme)
                );

            } else {

                applyTheme(nextTheme);

            }

        }
    );


    /* ==================== TOAST SYSTEM ==================== */

    const toastContainer = $("#toastContainer");

    function showToast(
        message,
        type = "info",
        duration = 3500
    ) {

        if (!toastContainer) return;

        const toast = document.createElement(
            "div"
        );

        toast.className =
            `toast toast-${type}`;

        const symbol = document.createElement(
            "span"
        );

        symbol.textContent = {

            success: "✓",
            error: "!",
            warning: "!",
            info: "i"

        }[type] || "i";

        symbol.style.fontWeight = "700";

        const text = document.createElement(
            "span"
        );

        text.textContent = message;

        toast.append(symbol, text);

        toastContainer.appendChild(toast);

        while (
            toastContainer.children.length > 4
        ) {

            toastContainer.firstElementChild.remove();

        }

        window.setTimeout(() => {

            toast.classList.add("closing");

            window.setTimeout(
                () => toast.remove(),
                reducedMotion.matches ? 0 : 300
            );

        }, duration);

    }


    /* ==================== UPLOAD STATE ==================== */

    const form = $("#analysisForm");

    const subjectInput = $("#subjectName");

    const syllabusInput = $("#syllabusInput");

    const questionInput = $("#questionInput");

    const syllabusZone = $("#syllabusDropZone");

    const questionZone = $("#questionDropZone");

    const syllabusList = $("#syllabusFileList");

    const questionList = $("#questionFileList");

    const uploadError = $("#uploadError");

    const fileCount = $("#fileCount");

    const totalFileSize = $("#totalFileSize");

    const resetButton = $("#resetButton");

    const analyzeButton = $("#analyzeButton");

    let syllabusFile = null;

    let questionFiles = [];

    let submitting = false;

    let supportsDataTransfer = false;

    try {

        new DataTransfer();

        supportsDataTransfer = true;

    } catch {

        supportsDataTransfer = false;

    }


    /* ==================== FILE UTILITIES ==================== */

    function formatSize(bytes) {

        if (bytes < 1024) {

            return `${bytes} B`;

        }

        if (bytes < MB) {

            return `${(bytes / 1024).toFixed(1)} KB`;

        }

        return `${(bytes / MB).toFixed(2)} MB`;

    }

    function fileKey(file) {

        return [

            file.name.toLowerCase(),
            file.size,
            file.lastModified

        ].join("::");

    }

    function totalBytes() {

        return (

            (syllabusFile?.size || 0)

            + questionFiles.reduce(
                (sum, file) => sum + file.size,
                0
            )

        );

    }

    function setUploadError(message = "") {

        if (!uploadError) return;

        uploadError.textContent = message;

        uploadError.hidden = !message;

    }

    function validateFile(file) {

        if (!file) {

            return "No file selected.";

        }

        if (!/\.pdf$/i.test(file.name)) {

            return `${file.name} is not a PDF file.`;

        }

        if (file.size === 0) {

            return `${file.name} is empty.`;

        }

        if (file.size > MAX_FILE_SIZE) {

            return `${file.name} exceeds the 30 MB limit.`;

        }

        return null;

    }

    function syncFileInputs() {

        if (!supportsDataTransfer) {

            return;

        }

        if (syllabusInput) {

            const transfer = new DataTransfer();

            if (syllabusFile) {

                transfer.items.add(syllabusFile);

            }

            syllabusInput.files = transfer.files;

        }

        if (questionInput) {

            const transfer = new DataTransfer();

            questionFiles.forEach(
                file => transfer.items.add(file)
            );

            questionInput.files = transfer.files;

        }

    }


    /* ==================== UPLOAD UI ==================== */

    function createFileItem(
        file,
        onRemove
    ) {

        const item = document.createElement(
            "div"
        );

        item.className = "file-item";

        const icon = document.createElement(
            "div"
        );

        icon.className = "file-icon";

        icon.textContent = "PDF";

        const info = document.createElement(
            "div"
        );

        info.className = "file-info";

        const name = document.createElement(
            "span"
        );

        name.className = "file-name";

        name.textContent = file.name;

        name.title = file.name;

        const size = document.createElement(
            "span"
        );

        size.className = "file-size";

        size.textContent = formatSize(
            file.size
        );

        info.append(name, size);

        const remove = document.createElement(
            "button"
        );

        remove.type = "button";

        remove.className = "remove-file";

        remove.textContent = "×";

        remove.style.fontSize = "22px";

        remove.title = "Remove file";

        remove.setAttribute(
            "aria-label",
            `Remove ${file.name}`
        );

        remove.addEventListener(
            "click",
            event => {

                event.stopPropagation();

                if (submitting) return;

                remove.disabled = true;

                // Update state immediately so a removed
                // document cannot be submitted accidentally.

                onRemove();

                item.classList.add("removing");

                window.setTimeout(
                    () => renderUploads(),
                    reducedMotion.matches ? 0 : 350
                );

                showToast(
                    `${file.name} removed.`,
                    "info"
                );

            }
        );

        item.append(
            icon,
            info,
            remove
        );

        return item;

    }

    function updateUploadSummary() {

        const count =

            (syllabusFile ? 1 : 0)

            + questionFiles.length;

        if (fileCount) {

            fileCount.textContent =

                `${count} file${count === 1 ? "" : "s"} selected`;

        }

        if (totalFileSize) {

            totalFileSize.textContent =

                `${(totalBytes() / MB).toFixed(2)} MB / 60 MB`;

            totalFileSize.style.color =

                totalBytes() > MAX_TOTAL_SIZE

                    ? "var(--danger)"

                    : "";

        }

        syllabusZone?.classList.toggle(
            "has-files",
            Boolean(syllabusFile)
        );

        questionZone?.classList.toggle(
            "has-files",
            questionFiles.length > 0
        );

    }


    function reconcileFiles(container, files, removeHandler) {

        if (!container) return;

        const existing = new Map(

            Array.from(container.children).map(
                item => [item.dataset.uploadKey, item]
            )

        );

        const desired = new Set(files.map(fileKey));

        for (const [key, item] of existing) {

            if (!desired.has(key)) {

                item.remove();

                existing.delete(key);

            }

        }

        files.forEach(file => {

            const key = fileKey(file);

            // Existing cards remain untouched.
            // Only newly added files animate.

            if (existing.has(key)) return;

            const item = createFileItem(
                file,
                () => removeHandler(file)
            );

            item.dataset.uploadKey = key;

            container.appendChild(item);

        });

    }

    function renderUploads() {

        syncFileInputs();

        reconcileFiles(

            syllabusList,

            syllabusFile ? [syllabusFile] : [],

            () => {

                syllabusFile = null;

                syncFileInputs();

                updateUploadSummary();

                setUploadError();

            }

        );

        reconcileFiles(

            questionList,

            questionFiles,

            file => {

                questionFiles = questionFiles.filter(
                    item => fileKey(item) !== fileKey(file)
                );

                syncFileInputs();

                updateUploadSummary();

                setUploadError();

            }

        );

        updateUploadSummary();

    }

    /* ==================== FILE SELECTION ==================== */

    function addSyllabus(files) {

        if (submitting || !files.length) return;

        setUploadError();

        if (files.length > 1) {

            showToast(
                "Only one syllabus PDF is allowed.",
                "warning"
            );

        }

        const file = files[0];

        const error = validateFile(file);

        if (error) {

            setUploadError(error);

            showToast(error, "error");

            renderUploads();

            return;

        }

        if (

            questionFiles.some(

                item => fileKey(item) === fileKey(file)

            )

        ) {

            const message =

                "This PDF is already selected as a question paper.";

            setUploadError(message);

            showToast(message, "warning");

            renderUploads();

            return;

        }

        const proposedSize =

            totalBytes()

            - (syllabusFile?.size || 0)

            + file.size;

        if (proposedSize > MAX_TOTAL_SIZE) {

            const message =

                "Combined upload must not exceed 60 MB.";

            setUploadError(message);

            showToast(message, "error");

            renderUploads();

            return;

        }

        syllabusFile = file;

        renderUploads();

        showToast(
            "Syllabus document selected.",
            "success"
        );

    }

    function addQuestionFiles(files) {

        if (submitting || !files.length) return;

        setUploadError();

        let added = 0;

        let duplicates = 0;

        const errors = [];

        const existing = new Set(

            questionFiles.map(fileKey)

        );

        if (syllabusFile) {

            existing.add(
                fileKey(syllabusFile)
            );

        }

        for (const file of files) {

            const error = validateFile(file);

            if (error) {

                errors.push(error);

                continue;

            }

            const key = fileKey(file);

            if (existing.has(key)) {

                duplicates++;

                continue;

            }

            if (

                questionFiles.length
                >= MAX_QUESTION_FILES

            ) {

                errors.push(

                    "Maximum 20 question paper PDFs allowed."

                );

                break;

            }

            if (

                totalBytes() + file.size

                > MAX_TOTAL_SIZE

            ) {

                errors.push(

                    "Combined upload must not exceed 60 MB."

                );

                continue;

            }

            questionFiles.push(file);

            existing.add(key);

            added++;

        }

        renderUploads();

        if (added) {

            showToast(

                `${added} question paper PDF${added === 1 ? "" : "s"} added.`,

                "success"

            );

        }

        if (duplicates) {

            showToast(

                `${duplicates} duplicate file${duplicates === 1 ? "" : "s"} skipped.`,

                "warning"

            );

        }

        if (errors.length) {

            const message =

                [...new Set(errors)].join(" ");

            setUploadError(message);

            showToast(message, "error", 5000);

        }

    }


    /* ==================== DRAG AND DROP ==================== */

    function bindDropZone(
        zone,
        input,
        handler
    ) {

        if (!zone || !input) return;

        // JavaScript performs file validation.
        // This also enables the FormData fallback.

        input.required = false;

        input.tabIndex = -1;

        zone.addEventListener(

            "click",

            event => {

                if (

                    event.target === input

                    || submitting

                ) return;

                input.click();

            }

        );

        zone.addEventListener(

            "keydown",

            event => {

                if (

                    event.target === input

                    || submitting

                ) return;

                if (

                    event.key === "Enter"

                    || event.key === " "

                ) {

                    event.preventDefault();

                    input.click();

                }

            }

        );

        input.addEventListener(

            "change",

            () => {

                const files = Array.from(

                    input.files || []

                );

                // Reset so the same file can be selected again.

                input.value = "";

                handler(files);

            }

        );

        let dragDepth = 0;

        zone.addEventListener(

            "dragenter",

            event => {

                event.preventDefault();

                dragDepth++;

                zone.classList.add("drag-over");

            }

        );

        zone.addEventListener(

            "dragover",

            event => {

                event.preventDefault();

                if (event.dataTransfer) {

                    event.dataTransfer.dropEffect = "copy";

                }

            }

        );

        zone.addEventListener(

            "dragleave",

            event => {

                event.preventDefault();

                dragDepth = Math.max(

                    dragDepth - 1,

                    0

                );

                if (dragDepth === 0) {

                    zone.classList.remove("drag-over");

                }

            }

        );

        zone.addEventListener(

            "drop",

            event => {

                event.preventDefault();

                dragDepth = 0;

                zone.classList.remove("drag-over");

                if (submitting) return;

                handler(

                    Array.from(

                        event.dataTransfer?.files || []

                    )

                );

            }

        );

    }

    bindDropZone(

        syllabusZone,

        syllabusInput,

        addSyllabus

    );

    bindDropZone(

        questionZone,

        questionInput,

        addQuestionFiles

    );

    // Prevent accidental navigation when a file
    // is dropped outside an upload area.

    window.addEventListener(

        "dragover",

        event => {

            if (

                Array.from(

                    event.dataTransfer?.types || []

                ).includes("Files")

            ) {

                event.preventDefault();

            }

        }

    );

    window.addEventListener(

        "drop",

        event => {

            if (

                event.dataTransfer?.files.length

            ) {

                event.preventDefault();

            }

        }

    );


    /* ==================== CLEAR FILES ==================== */

    resetButton?.addEventListener(

        "click",

        () => {

            if (submitting) return;

            syllabusFile = null;

            questionFiles = [];

            if (syllabusInput) {

                syllabusInput.value = "";

            }

            if (questionInput) {

                questionInput.value = "";

            }

            setUploadError();

            renderUploads();

            showToast(

                "All selected files cleared.",

                "info"

            );

        }

    );

    renderUploads();


    /* ==================== LOADING EXPERIENCE ==================== */

    const loadingOverlay = $("#loadingOverlay");

    const loadingMessage = $("#loadingMessage");

    const elapsedTime = $("#elapsedTime");

    let loadingTimer = null;

    let startedAt = 0;

    function showLoading() {

        submitting = true;

        startedAt = Date.now();

        if (loadingOverlay) {

            loadingOverlay.hidden = false;

        }

        if (analyzeButton) {

            analyzeButton.disabled = true;

        }

        document.body.style.overflow = "hidden";

        if (loadingMessage) {

            loadingMessage.textContent =

                "Processing your academic documents. " +

                "Scanned PDFs and AI analysis may take additional time.";

        }

        if (elapsedTime) {

            elapsedTime.textContent =

                "0 seconds elapsed";

        }

        window.clearInterval(loadingTimer);

        loadingTimer = window.setInterval(

            () => {

                const seconds = Math.floor(

                    (Date.now() - startedAt) / 1000

                );

                if (elapsedTime) {

                    const minutes = Math.floor(

                        seconds / 60

                    );

                    const remainder = seconds % 60;

                    elapsedTime.textContent =

                        minutes > 0

                            ? `${minutes}m ${remainder}s elapsed`

                            : `${seconds} seconds elapsed`;

                }

            },

            1000

        );

    }

    function hideLoading() {

        submitting = false;

        window.clearInterval(loadingTimer);

        loadingTimer = null;

        if (loadingOverlay) {

            loadingOverlay.hidden = true;

        }

        if (analyzeButton) {

            analyzeButton.disabled = false;

        }

        document.body.style.overflow = "";

    }


    /* ==================== FORM SUBMISSION ==================== */

    form?.addEventListener(

        "submit",

        async event => {

            event.preventDefault();

            if (submitting) return;

            setUploadError();

            const subject =

                subjectInput?.value.trim() || "";

            if (!subject) {

                setUploadError(

                    "Please enter a subject name."

                );

                subjectInput?.focus();

                return;

            }

            if (!syllabusFile) {

                setUploadError(

                    "Please upload a syllabus PDF."

                );

                syllabusZone?.focus();

                return;

            }

            if (!questionFiles.length) {

                setUploadError(

                    "Please upload at least one question paper PDF."

                );

                questionZone?.focus();

                return;

            }

            if (totalBytes() > MAX_TOTAL_SIZE) {

                setUploadError(

                    "Combined upload must not exceed 60 MB."

                );

                return;

            }

            // FormData is built from the selected state,
            // including drag-and-drop and removed files.

            const payload = new FormData();

            payload.append(

                "subject_name",

                subject

            );

            payload.append(

                "syllabus",

                syllabusFile,

                syllabusFile.name

            );

            questionFiles.forEach(file => {

                payload.append(

                    "question_papers",

                    file,

                    file.name

                );

            });

            showLoading();

            try {

                const response = await fetch(

                    form.action,

                    {

                        method: "POST",

                        body: payload,

                        headers: {

                            "X-Requested-With":

                                "ExamScope"

                        }

                    }

                );

                const html = await response.text();

                const parsed = new DOMParser()

                    .parseFromString(

                        html,

                        "text/html"

                    );

                const serverError = parsed.querySelector(

                    ".alert-error p"

                );

                if (

                    !response.ok

                    || (serverError && !parsed.querySelector("#dashboard"))

                ) {

                    throw new Error(

                        serverError?.textContent.trim()

                        || `Analysis request failed (${response.status}).`

                    );

                }

                if (!parsed.querySelector("#dashboard")) {

                    throw new Error(

                        "The server did not return a valid analysis dashboard."

                    );

                }

                try {

                    sessionStorage.setItem(

                        "examscope-scroll-dashboard",

                        "true"

                    );

                } catch {

                    // Scrolling is optional.

                }

                // Render the server-generated Jinja page.
                // Scripts initialize again after the page replacement.

                document.open();

                document.write(html);

                document.close();

            } catch (error) {

                hideLoading();

                const message =

                    error.message

                    || "Unable to complete analysis.";

                setUploadError(message);

                showToast(

                    message,

                    "error",

                    6000

                );

            }

        }

    );

    // Restore UI after browser back/forward navigation.

    window.addEventListener(

        "pageshow",

        event => {

            if (event.persisted) {

                hideLoading();

                renderUploads();

            }

        }

    );


    /* ==================== DASHBOARD NAVIGATION ==================== */

    const dashboard = $("#dashboard");

    const tabs = $$(".tab-button");

    const panels = $$(".tab-panel");

    const tabNavigation = $(

        ".analysis-navigation"

    );

    let activeTab =

        tabs.find(

            tab => tab.classList.contains("active")

        )?.dataset.tab || "units";

    let changingTab = false;

    tabNavigation?.setAttribute(

        "role",

        "tablist"

    );

    tabs.forEach((tab, index) => {

        const panelId =

            `tab-${tab.dataset.tab}`;

        tab.id =

            `navigation-tab-${index}`;

        tab.setAttribute("role", "tab");

        tab.setAttribute(

            "aria-controls",

            panelId

        );

        tab.tabIndex =

            tab.dataset.tab === activeTab

                ? 0

                : -1;

        const panel = document.getElementById(

            panelId

        );

        if (panel) {

            panel.setAttribute(

                "role",

                "tabpanel"

            );

            panel.setAttribute(

                "aria-labelledby",

                tab.id

            );

        }

    });

    function activateTab(name) {

        if (

            changingTab

            || name === activeTab

        ) return;

        const current = document.getElementById(

            `tab-${activeTab}`

        );

        const next = document.getElementById(

            `tab-${name}`

        );

        if (!next) return;

        changingTab = true;

        function switchPanels() {

            panels.forEach(panel => {

                panel.hidden =

                    panel !== next;

                panel.classList.toggle(

                    "active",

                    panel === next

                );

                panel.classList.remove(

                    "closing"

                );

            });

            tabs.forEach(tab => {

                const selected =

                    tab.dataset.tab === name;

                tab.classList.toggle(

                    "active",

                    selected

                );

                tab.setAttribute(

                    "aria-selected",

                    String(selected)

                );

                tab.tabIndex =

                    selected ? 0 : -1;

            });

            activeTab = name;

            changingTab = false;

            applySearch();

        }

        if (

            current

            && !reducedMotion.matches

        ) {

            current.classList.remove("active");

            current.classList.add("closing");

            window.setTimeout(

                switchPanels,

                260

            );

        } else {

            switchPanels();

        }

    }

    tabs.forEach(tab => {

        tab.addEventListener(

            "click",

            () => activateTab(

                tab.dataset.tab

            )

        );

        tab.addEventListener(

            "keydown",

            event => {

                const index = tabs.indexOf(tab);

                let nextIndex;

                if (event.key === "ArrowRight") {

                    nextIndex =

                        (index + 1) % tabs.length;

                } else if (

                    event.key === "ArrowLeft"

                ) {

                    nextIndex =

                        (index - 1 + tabs.length)

                        % tabs.length;

                } else if (

                    event.key === "Home"

                ) {

                    nextIndex = 0;

                } else if (

                    event.key === "End"

                ) {

                    nextIndex = tabs.length - 1;

                } else {

                    return;

                }

                event.preventDefault();

                tabs[nextIndex].focus();

                activateTab(

                    tabs[nextIndex].dataset.tab

                );

            }

        );

    });


    /* ==================== MAC-INSPIRED ACCORDIONS ==================== */

    const accordionAnimations = new WeakMap();

    function stopAccordionAnimation(details) {

        const animation =

            accordionAnimations.get(details);

        if (animation) {

            animation.cancel();

            accordionAnimations.delete(details);

        }

        details.classList.remove(

            "is-animating"

        );

        details.style.height = "";

        details.style.overflow = "";

    }

    function animateAccordion(details) {

        const summary =

            details.querySelector(":scope > summary");

        if (!summary) return;

        summary.addEventListener(

            "click",

            event => {

                if (

                    reducedMotion.matches

                    || !details.animate

                ) {

                    return;

                }

                event.preventDefault();

                if (

                    accordionAnimations.has(details)

                ) {

                    return;

                }

                const opening = !details.open;

                const startHeight =

                    details.getBoundingClientRect().height;

                details.classList.add(

                    "is-animating"

                );

                details.style.overflow = "hidden";

                if (opening) {

                    details.open = true;

                }

                const endHeight = opening

                    ? details.scrollHeight

                        + details.offsetHeight

                        - details.clientHeight

                    : summary.offsetHeight

                        + details.offsetHeight

                        - details.clientHeight;

                const content = Array.from(

                    details.children

                ).filter(

                    child => child !== summary

                );

                details.style.height =

                    `${startHeight}px`;

                const duration = opening

                    ? 460

                    : 340;

                const easing =

                    "cubic-bezier(0.22, 1, 0.36, 1)";

                const animation = details.animate(

                    [

                        {

                            height: `${startHeight}px`

                        },

                        {

                            height: `${endHeight}px`

                        }

                    ],

                    {

                        duration,

                        easing,

                        fill: "both"

                    }

                );

                accordionAnimations.set(

                    details,

                    animation

                );

                const contentAnimations =

                    content.map(child =>

                        child.animate(

                            opening

                                ? [

                                    {

                                        opacity: 0,

                                        transform:

                                            "perspective(800px) scale(0.96, 0.88) translateY(-8px)"

                                    },

                                    {

                                        opacity: 1,

                                        transform:

                                            "scale(1) translateY(0)"

                                    }

                                ]

                                : [

                                    {

                                        opacity: 1,

                                        transform:

                                            "scale(1)"

                                    },

                                    {

                                        opacity: 0,

                                        transform:

                                            "perspective(800px) scale(0.94, 0.82) translateY(-5px)"

                                    }

                                ],

                            {

                                duration,

                                easing,

                                fill: "both"

                            }

                        )

                    );

                function finish() {

                    accordionAnimations.delete(

                        details

                    );

                    details.open = opening;

                    animation.cancel();

                    contentAnimations.forEach(

                        item => item.cancel()

                    );

                    details.classList.remove(

                        "is-animating"

                    );

                    details.style.height = "";

                    details.style.overflow = "";

                }

                animation.onfinish = finish;

                animation.oncancel = () => {

                    contentAnimations.forEach(

                        item => item.cancel()

                    );

                };

            }

        );

    }

    $$(".unit-card, .nested-details")

        .forEach(animateAccordion);


    /* ==================== SEARCH ENGINE ==================== */

    const searchInput = $("#resultSearch");

    const searchStatus = $("#searchStatus");

    const savedOpenStates = new Map();

    let searchActive = false;

    let searchTimer = null;

    function normalizeSearch(text) {

        return String(text || "")

            .toLocaleLowerCase()

            .replace(/\s+/g, " ")

            .trim();

    }

    function textMatches(

        element,

        terms

    ) {

        const text = normalizeSearch(

            element.textContent

        );

        return terms.every(

            term => text.includes(term)

        );

    }

    function clearSearchFilters() {

        $$(

            "[data-search-hidden='true']"

        ).forEach(element => {

            element.hidden = false;

            delete element.dataset.searchHidden;

        });

    }

    function setSearchVisibility(

        element,

        visible

    ) {

        element.hidden = !visible;

        if (!visible) {

            element.dataset.searchHidden = "true";

        } else {

            delete element.dataset.searchHidden;

        }

    }

    function applySearch() {

        if (!searchInput) return;

        const query = normalizeSearch(

            searchInput.value

        );

        clearSearchFilters();

        if (!query) {

            if (searchActive) {

                savedOpenStates.forEach(

                    (open, details) => {

                        stopAccordionAnimation(details);

                        details.open = open;

                    }

                );

                savedOpenStates.clear();

            }

            searchActive = false;

            if (searchStatus) {

                searchStatus.textContent = "";

            }

            return;

        }

        if (!searchActive) {

            $$("details", dashboard || document)

                .forEach(details => {

                    savedOpenStates.set(

                        details,

                        details.open

                    );

                });

        }

        searchActive = true;

        const panel = document.getElementById(

            `tab-${activeTab}`

        );

        if (!panel) return;

        const terms = query.split(" ");

        let count = 0;

        if (activeTab === "units") {

            $$(".unit-card", panel)

                .forEach(unit => {

                    stopAccordionAnimation(unit);

                    const questions = $$(

                        ".question-card",

                        unit

                    );

                    const topics = $$(

                        ".topic-tag",

                        unit

                    );

                    const heading = $(

                        ".unit-header",

                        unit

                    );

                    const headerMatch =

                        heading

                        && textMatches(heading, terms);

                    let unitHasMatch =

                        Boolean(headerMatch);

                    questions.forEach(question => {

                        const match =

                            headerMatch

                            || textMatches(question, terms);

                        setSearchVisibility(

                            question,

                            Boolean(match)

                        );

                        if (match) {

                            unitHasMatch = true;

                            count++;

                        }

                    });

                    topics.forEach(topic => {

                        const match =

                            headerMatch

                            || textMatches(topic, terms);

                        setSearchVisibility(

                            topic,

                            Boolean(match)

                        );

                        if (match) {

                            unitHasMatch = true;

                            count++;

                            const parent = topic.closest(

                                ".nested-details"

                            );

                            if (parent) {

                                parent.open = true;

                            }

                        }

                    });

                    setSearchVisibility(

                        unit,

                        unitHasMatch

                    );

                    if (unitHasMatch) {

                        unit.open = true;

                    }

                });

        } else {

            $$(".searchable", panel)

                .forEach(item => {

                    const matches = textMatches(

                        item,

                        terms

                    );

                    setSearchVisibility(

                        item,

                        matches

                    );

                    if (matches) {

                        count++;

                        $$("details", item)

                            .forEach(details => {

                                details.open = true;

                            });

                    }

                });

        }

        if (searchStatus) {

            searchStatus.textContent = count

                ? `${count} matching item${count === 1 ? "" : "s"}`

                : "No matching results";

        }

    }

    searchInput?.addEventListener(

        "input",

        () => {

            window.clearTimeout(searchTimer);

            searchTimer = window.setTimeout(

                applySearch,

                100

            );

        }

    );

    searchInput?.addEventListener(

        "keydown",

        event => {

            if (event.key === "Escape") {

                searchInput.value = "";

                applySearch();

            }

        }

    );


    /* ==================== ANIMATED METRICS ==================== */

    function animateCounter(element) {

        const target = Number(

            element.dataset.count

        );

        if (!Number.isFinite(target)) return;

        if (reducedMotion.matches) {

            element.textContent = target;

            return;

        }

        const start = performance.now();

        const duration = 950;

        function update(now) {

            const progress = Math.min(

                (now - start) / duration,

                1

            );

            const eased =

                1 - Math.pow(1 - progress, 3);

            element.textContent = Math.round(

                target * eased

            );

            if (progress < 1) {

                requestAnimationFrame(update);

            }

        }

        requestAnimationFrame(update);

    }

    if ("IntersectionObserver" in window) {

        const counterObserver =

            new IntersectionObserver(

                entries => {

                    entries.forEach(entry => {

                        if (entry.isIntersecting) {

                            animateCounter(

                                entry.target

                            );

                            counterObserver.unobserve(

                                entry.target

                            );

                        }

                    });

                },

                {

                    threshold: 0.35

                }

            );

        $$("[data-count]").forEach(

            element => counterObserver.observe(element)

        );

    }


    /* ==================== CURSOR-RESPONSIVE 3D ==================== */

    const tiltElements = $$(

        ".metric-card, .feature-card"

    );

    tiltElements.forEach(card => {

        let frame = null;

        let pointerX = 0;

        let pointerY = 0;

        card.addEventListener(

            "pointermove",

            event => {

                if (

                    reducedMotion.matches

                    || !desktopPointer.matches

                    || event.pointerType === "touch"

                ) return;

                pointerX = event.clientX;

                pointerY = event.clientY;

                if (frame !== null) return;

                frame = requestAnimationFrame(() => {

                    const rect =

                        card.getBoundingClientRect();

                    const x =

                        (pointerX - rect.left)

                        / rect.width;

                    const y =

                        (pointerY - rect.top)

                        / rect.height;

                    const rotateX =

                        (0.5 - y) * 6;

                    const rotateY =

                        (x - 0.5) * 6;

                    card.style.transition =

                        "transform 150ms ease-out, " +

                        "box-shadow 300ms ease, " +

                        "border-color 300ms ease";

                    card.style.transform =

                        `perspective(1000px) ` +

                        `rotateX(${rotateX}deg) ` +

                        `rotateY(${rotateY}deg) ` +

                        `translateY(-4px)`;

                    frame = null;

                });

            }

        );

        function resetTilt() {

            if (frame !== null) {

                cancelAnimationFrame(frame);

                frame = null;

            }

            card.style.transition =

                "transform 550ms cubic-bezier(0.22, 1, 0.36, 1)";

            card.style.transform =

                "perspective(1000px) rotateX(0deg) rotateY(0deg) translateY(0)";

            window.setTimeout(() => {

                if (!card.matches(":hover")) {

                    card.style.transition = "";

                    card.style.transform = "";

                }

            }, 550);

        }

        card.addEventListener(

            "pointerleave",

            resetTilt

        );

        card.addEventListener(

            "pointercancel",

            resetTilt

        );

    });


    /* ==================== ANIMATED SCROLL ==================== */

    const backToTop = $("#backToTop");

    let scrollScheduled = false;

    function updateScrollControls() {

        if (backToTop) {

            backToTop.hidden =

                window.scrollY < 500;

        }

        scrollScheduled = false;

    }

    window.addEventListener(

        "scroll",

        () => {

            if (scrollScheduled) return;

            scrollScheduled = true;

            requestAnimationFrame(

                updateScrollControls

            );

        },

        {

            passive: true

        }

    );

    backToTop?.addEventListener(

        "click",

        () => {

            window.scrollTo({

                top: 0,

                behavior: reducedMotion.matches

                    ? "instant"

                    : "smooth"

            });

        }

    );

    updateScrollControls();


    /* ==================== AUTO DASHBOARD SCROLL ==================== */

    if (dashboard) {

        let shouldScroll = true;

        try {

            sessionStorage.removeItem(

                "examscope-scroll-dashboard"

            );

        } catch {

            // Browser storage may be unavailable.

        }

        if (shouldScroll) {

            window.setTimeout(

                () => {

                    dashboard.scrollIntoView({

                        behavior:

                            reducedMotion.matches

                                ? "instant"

                                : "smooth",

                        block: "start"

                    });

                },

                reducedMotion.matches

                    ? 0

                    : 350

            );

        }

    }


    /* ==================== PRINT / PDF EXPORT ==================== */

    const printButton = $("#printButton");

    let printState = null;

    function preparePrint() {

        if (!dashboard || printState) return;

        printState = {

            details: $$("details", dashboard)

                .map(element => ({

                    element,

                    open: element.open

                })),

            panels: panels.map(element => ({

                element,

                hidden: element.hidden

            })),

            hiddenItems: $$(

                "[data-search-hidden='true']"

            )

        };

        printState.details.forEach(item => {

            stopAccordionAnimation(item.element);

            item.element.open = true;

        });

        printState.panels.forEach(item => {

            item.element.hidden = false;

        });

        printState.hiddenItems.forEach(

            element => element.hidden = false

        );

    }

    function restorePrint() {

        if (!printState) return;

        printState.details.forEach(item => {

            item.element.open = item.open;

        });

        printState.panels.forEach(item => {

            item.element.hidden = item.hidden;

        });

        printState.hiddenItems.forEach(

            element => element.hidden = true

        );

        printState = null;

    }

    printButton?.addEventListener(

        "click",

        () => {

            preparePrint();

            window.print();

        }

    );

    window.addEventListener(

        "beforeprint",

        preparePrint

    );

    window.addEventListener(

        "afterprint",

        restorePrint

    );


    /* ==================== RESPONSIVE SAFETY ==================== */

    let resizeTimer = null;

    window.addEventListener(

        "resize",

        () => {

            window.clearTimeout(resizeTimer);

            resizeTimer = window.setTimeout(

                () => {

                    tiltElements.forEach(card => {

                        card.style.transform = "";

                        card.style.transition = "";

                    });

                },

                150

            );

        },

        {

            passive: true

        }

    );


    /* ==================== INITIALIZATION ==================== */

    console.info(

        "ExamScope interface initialized successfully."

    );

});


document.addEventListener("DOMContentLoaded", () => {

    const dialog =
        document.getElementById("featureDialog");

    if (!dialog || !dialog.showModal) return;

    const content = {

        semantic: [
            "Semantic Analysis",
            "ExamScope compares the meaning of examination questions using sentence embeddings, rather than relying only on identical words.",
            "Identify possible repeated questions",
            "Recognize similar academic concepts",
            "Compare differently worded questions"
        ],

        ocr: [
            "Intelligent OCR",
            "Optical Character Recognition extracts machine-readable text from scanned documents and embedded images.",
            "Selective OCR processing",
            "Supported page orientation correction",
            "Extraction quality warnings"
        ],

        mapping: [
            "Syllabus Mapping",
            "AI-assisted semantic matching and adaptive reranking suggest relevant syllabus topics for extracted questions.",
            "Explore unit-wise question distribution",
            "Understand syllabus topic coverage",
            "Review uncertain mappings"
        ]

    };

    let trigger = null;

    document.querySelectorAll(".feature-trigger")
        .forEach(button => {

            button.addEventListener("click", () => {

                const item = content[button.dataset.feature];

                if (!item || dialog.open) return;

                trigger = button;

                document.getElementById(
                    "featureDialogTitle"
                ).textContent = item[0];

                document.getElementById(
                    "featureDialogDescription"
                ).textContent = item[1];

                const benefits = document.getElementById(
                    "featureDialogBenefits"
                );

                benefits.replaceChildren();

                item.slice(2).forEach(text => {

                    const row = document.createElement("div");

                    row.className = "dialog-benefit";

                    row.textContent = text;

                    benefits.appendChild(row);

                });

                dialog.showModal();

            });

        });

    function closeDialog() {

        if (!dialog.open ||
            dialog.classList.contains("closing")) return;

        const reduced = matchMedia(
            "(prefers-reduced-motion: reduce)"
        ).matches;

        dialog.classList.add("closing");

        setTimeout(() => {

            dialog.close();

            dialog.classList.remove("closing");

            trigger?.focus({ preventScroll: true });

        }, reduced ? 0 : 430);

    }

    document.getElementById("closeFeatureDialog")
        .addEventListener("click", closeDialog);

    document.getElementById("featureDialogDone")
        .addEventListener("click", closeDialog);

    dialog.addEventListener("cancel", event => {

        event.preventDefault();

        closeDialog();

    });

    dialog.addEventListener("click", event => {

        if (event.target === dialog) closeDialog();

    });

});







/* ========== KNOWLEDGE ATLAS ENGINE ========== */

document.addEventListener("DOMContentLoaded", () => {

    const reduce = matchMedia(
        "(prefers-reduced-motion: reduce)"
    );

    const desktop = matchMedia(
        "(hover: hover) and (pointer: fine)"
    );

    const dialog = document.getElementById(
        "featureDialog"
    );


    // =============================================
    // INTERACTIVE KNOWLEDGE ATLAS
    // =============================================

    const canvas = document.getElementById(
        "liquidCoreCanvas"
    );

    const stage = document.querySelector(
        ".immersive-visual"
    );

    if (!canvas || !stage) return;

    const ctx = canvas.getContext("2d");

    if (!ctx) return;

    let width = 0;

    let height = 0;

    let frame = null;

    let visible = true;

    let lastTime = 0;

    let clock = 0;

    let pointerX = 0;

    let pointerY = 0;

    let targetX = 0;

    let targetY = 0;

    let cursorX = -1000;

    let cursorY = -1000;

    let hovered = false;

    const points = [];

    const edges = [];

    const POINT_COUNT = 84;

    const GOLDEN_ANGLE = Math.PI * (3 - Math.sqrt(5));


    // Fibonacci sphere: evenly spaced 3D nodes.

    for (let i = 0; i < POINT_COUNT; i++) {

        const y = 1 - (i / (POINT_COUNT - 1)) * 2;

        const radius = Math.sqrt(1 - y * y);

        const angle = GOLDEN_ANGLE * i;

        points.push({

            x: Math.cos(angle) * radius,

            y,

            z: Math.sin(angle) * radius,

            phase: i * .73

        });

    }


    // Precompute connections only once.

    for (let i = 0; i < points.length; i++) {

        for (let j = i + 1; j < points.length; j++) {

            const a = points[i];

            const b = points[j];

            const distance = Math.hypot(

                a.x - b.x,

                a.y - b.y,

                a.z - b.z

            );

            if (distance < .49) {

                edges.push([i, j]);

            }

        }

    }


    // Three-dimensional rotation.

    function rotate(point, yaw, pitch) {

        const cy = Math.cos(yaw);

        const sy = Math.sin(yaw);

        const cx = Math.cos(pitch);

        const sx = Math.sin(pitch);

        const x = point.x * cy - point.z * sy;

        const z = point.x * sy + point.z * cy;

        return {

            x,

            y: point.y * cx - z * sx,

            z: point.y * sx + z * cx

        };

    }


    // Perspective projection.

    function project(point, radius) {

        const perspective = 3.8 / (3.8 - point.z);

        return {

            x: width * .5 +

                point.x * radius * perspective,

            y: height * .47 +

                point.y * radius * perspective,

            depth: (point.z + 1) * .5,

            perspective

        };

    }

    function resize() {

        width = stage.clientWidth;

        height = stage.clientHeight;

        if (!width || !height) return;

        const dpr = Math.min(

            window.devicePixelRatio || 1,

            1.5

        );

        canvas.width = Math.round(width * dpr);

        canvas.height = Math.round(height * dpr);

        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

        draw();

    }


    // =============================================
    // HOLOGRAPHIC ORBITAL RINGS
    // =============================================

    function drawOrbit(

        radius,

        angle,

        tilt,

        color,

        timeOffset

    ) {

        ctx.save();

        ctx.translate(width * .5, height * .47);

        ctx.rotate(angle);

        ctx.beginPath();

        ctx.ellipse(

            0, 0,

            radius,

            radius * tilt,

            0, 0, Math.PI * 2

        );

        ctx.strokeStyle = color;

        ctx.lineWidth = .8;

        ctx.stroke();

        // Floating orbital data particle.

        const phase = clock * .45 + timeOffset;

        const x = Math.cos(phase) * radius;

        const y = Math.sin(phase) * radius * tilt;

        ctx.beginPath();

        ctx.arc(x, y, 3, 0, Math.PI * 2);

        ctx.fillStyle = "#91efff";

        ctx.fill();

        ctx.restore();

    }


    // =============================================
    // RENDER THE KNOWLEDGE NETWORK
    // =============================================

    function draw() {

        if (!width || !height) return;

        ctx.clearRect(0, 0, width, height);

        const lightMode =

            document.documentElement.dataset.theme

            === "light";

        const radius = Math.min(

            width * .30,

            height * .30

        );

        const centerX = width * .5;

        const centerY = height * .47;


        // Ambient glow.

        const glow = ctx.createRadialGradient(

            centerX, centerY, 0,

            centerX, centerY, radius * 2

        );

        glow.addColorStop(

            0,

            lightMode

                ? "rgba(92,99,240,.13)"

                : "rgba(98,108,250,.20)"

        );

        glow.addColorStop(

            .55,

            lightMode

                ? "rgba(77,165,230,.06)"

                : "rgba(65,205,255,.07)"

        );

        glow.addColorStop(1, "transparent");

        ctx.fillStyle = glow;

        ctx.fillRect(0, 0, width, height);


        // Outer orbital structure.

        drawOrbit(

            radius * 1.54,

            -.48 + pointerX * .09,

            .38,

            "rgba(120,180,255,.30)",

            0

        );

        drawOrbit(

            radius * 1.65,

            .66 + pointerY * .10,

            .31,

            "rgba(174,142,255,.26)",

            2.2

        );

        drawOrbit(

            radius * 1.43,

            -.13,

            .82,

            "rgba(120,190,255,.15)",

            4.5

        );


        // Rotate and project nodes.

        const yaw = clock * .16 + pointerX * .9;

        const pitch = .16 + pointerY * .65;

        const projected = points.map(point => {

            const rotated = rotate(point, yaw, pitch);

            return project(rotated, radius);

        });


        // Draw connections with depth-aware opacity.

        for (const [i, j] of edges) {

            const a = projected[i];

            const b = projected[j];

            const depth = (a.depth + b.depth) * .5;

            const alpha = .06 + depth * .27;

            ctx.beginPath();

            ctx.moveTo(a.x, a.y);

            ctx.lineTo(b.x, b.y);

            ctx.strokeStyle = lightMode

                ? `rgba(65,90,190,${alpha})`

                : `rgba(121,188,255,${alpha})`;

            ctx.lineWidth = .5 + depth * .7;

            ctx.stroke();

        }


        // Render back nodes before foreground nodes.

        const ordered = projected.map(

            (node, index) => ({ ...node, index })

        ).sort(

            (a, b) => a.depth - b.depth

        );

        for (const node of ordered) {

            const pulse =

                .75 + .25 * Math.sin(

                    clock * 1.4 +

                    points[node.index].phase

                );

            const distance = Math.hypot(

                node.x - cursorX,

                node.y - cursorY

            );

            const attraction = hovered

                ? Math.max(0, 1 - distance / 75)

                : 0;

            const size =

                (1.25 + node.depth * 2.5)

                * pulse

                + attraction * 3.5;

            // Soft halo without costly shadow blur.

            if (node.depth > .55 || attraction > 0) {

                ctx.beginPath();

                ctx.arc(

                    node.x,

                    node.y,

                    size * 2.4,

                    0,

                    Math.PI * 2

                );

                ctx.fillStyle = lightMode

                    ? "rgba(76,115,225,.09)"

                    : "rgba(110,215,255,.09)";

                ctx.fill();

            }

            ctx.beginPath();

            ctx.arc(

                node.x,

                node.y,

                size,

                0,

                Math.PI * 2

            );

            const alpha =

                Math.min(

                    1,

                    .35 + node.depth * .6 + attraction

                );

            ctx.fillStyle = lightMode

                ? `rgba(58,96,202,${alpha})`

                : `rgba(157,228,255,${alpha})`;

            ctx.fill();

        }


        // Central intelligence core.

        const coreRadius = radius * .26;

        const core = ctx.createRadialGradient(

            centerX - coreRadius * .35,

            centerY - coreRadius * .4,

            0,

            centerX,

            centerY,

            coreRadius

        );

        core.addColorStop(0, "#effaff");

        core.addColorStop(.25, "#99e6ff");

        core.addColorStop(.65, "#7479ef");

        core.addColorStop(1, "rgba(100,88,220,.06)");

        ctx.beginPath();

        ctx.arc(

            centerX,

            centerY,

            coreRadius,

            0,

            Math.PI * 2

        );

        ctx.fillStyle = core;

        ctx.fill();


        // Minimal center identity.

        ctx.textAlign = "center";

        ctx.textBaseline = "middle";

        ctx.font =

            `650 ${Math.max(10, radius * .105)}px system-ui`;

        ctx.fillStyle = "#ffffff";

        ctx.fillText("AI", centerX, centerY);

    }


    // =============================================
    // SILKY INERTIAL CURSOR TRACKING
    // =============================================

    stage.addEventListener("pointermove", event => {

        if (

            reduce.matches

            || !desktop.matches

            || event.pointerType === "touch"

        ) return;

        const rect = stage.getBoundingClientRect();

        cursorX =

            (event.clientX - rect.left)

            / rect.width * width;

        cursorY =

            (event.clientY - rect.top)

            / rect.height * height;

        targetX = (cursorX / width - .5) * 2;

        targetY = (cursorY / height - .5) * 2;

        hovered = true;

    });

    stage.addEventListener("pointerleave", () => {

        targetX = 0;

        targetY = 0;

        hovered = false;

    });


    // =============================================
    // FRAME-RATE INDEPENDENT ANIMATION
    // =============================================

    function render(now) {

        frame = null;

        if (

            !visible

            || document.hidden

            || dialog?.open

        ) {

            lastTime = 0;

            return;

        }

        if (reduce.matches) {

            pointerX = 0;

            pointerY = 0;

            draw();

            return;

        }

        const dt = lastTime

            ? Math.min((now - lastTime) / 1000, .05)

            : 1 / 60;

        lastTime = now;

        clock += dt;

        const smoothing = 1 - Math.exp(-dt * 5.5);

        pointerX +=

            (targetX - pointerX) * smoothing;

        pointerY +=

            (targetY - pointerY) * smoothing;

        draw();

        frame = requestAnimationFrame(render);

    }

    function start() {

        if (

            frame === null

            && visible

            && !document.hidden

            && !dialog?.open

        ) {

            lastTime = 0;

            frame = requestAnimationFrame(render);

        }

    }

    resize();

    stage.classList.add("atlas-ready");

    start();


    // =============================================
    // PERFORMANCE MANAGEMENT
    // =============================================

    if ("ResizeObserver" in window) {

        new ResizeObserver(resize).observe(stage);

    } else {

        window.addEventListener("resize", resize);

    }

    if ("IntersectionObserver" in window) {

        new IntersectionObserver(entries => {

            visible = entries[0].isIntersecting;

            if (!visible && frame !== null) {

                cancelAnimationFrame(frame);

                frame = null;

            }

            if (visible) start();

        }).observe(stage);

    }

    document.addEventListener(

        "visibilitychange",

        () => {

            if (document.hidden && frame !== null) {

                cancelAnimationFrame(frame);

                frame = null;

            } else {

                start();

            }

        }

    );

    dialog?.addEventListener("close", start);

    reduce.addEventListener?.("change", start);

    new MutationObserver(() => draw()).observe(

        document.documentElement,

        {

            attributes: true,

            attributeFilter: ["data-theme"]

        }

    );

    console.info(

        "ExamScope Knowledge Atlas initialized."

    );

});





/* ========== SCROLL LINKED EXPERIENCE V4 ========== */

document.addEventListener("DOMContentLoaded", () => {

    const reduce = matchMedia(

        "(prefers-reduced-motion: reduce)"

    );

    if (reduce.matches) return;

    const dialog = document.getElementById(

        "featureDialog"

    );

    const targets = Array.from(

        document.querySelectorAll(

            ".workspace-section > .section-heading, " +

            ".workspace-card, " +

            ".dashboard-heading, " +

            ".analysis-status, " +

            ".warnings-container, " +

            ".metrics-grid, " +

            ".coverage-grid, " +

            ".distribution-panel, " +

            ".unit-card, " +

            ".repeat-card, " +

            ".review-card, " +

            ".document-card, " +

            ".years-panel, " +

            ".analysis-disclaimer, " +

            ".about-section > .section-heading, " +

            ".features-grid, " +

            ".footer-container"

        )

    );

    const states = new Map();

    const nearby = new Set(targets);

    let frame = null;

    let previousTime = 0;


    function clamp(value, min, max) {

        return Math.max(

            min,

            Math.min(max, value)

        );

    }

    function smoothstep(value) {

        return value * value * (3 - 2 * value);

    }


    // Calculate stable, untransformed layout position.
    // Avoid measuring the changing visual transform itself.

    function layoutTop(element) {

        let top = 0;

        let current = element;

        while (current) {

            top += current.offsetTop;

            current = current.offsetParent;

        }

        return top - window.scrollY;

    }


    // Progress is calculated from actual scroll position,
    // rather than triggering a fixed entrance animation.

    function calculateProgress(element) {

        if (!element.offsetHeight) {

            return 1;

        }

        if (

            element.contains(document.activeElement)

            || dialog?.open

            || reduce.matches

        ) {

            return 1;

        }

        const vh = window.innerHeight;

        const top = layoutTop(element);

        const height = element.offsetHeight;

        const bottom = top + height;

        // Expand while approaching the viewport.
        // Remain fully expanded across the reading area.

        const entering = clamp(

            (vh - top) / (vh * .38),

            0,

            1

        );

        const leaving = clamp(

            bottom / (vh * .22),

            0,

            1

        );

        return smoothstep(

            Math.min(entering, leaving)

        );

    }


    // Apply a depth-based unfolding effect.

    function paint(element, progress) {

        const mobile = window.innerWidth <= 600;

        const workspace = element.classList.contains(

            "workspace-card"

        );

        const remaining = 1 - progress;

        const widthDepth = mobile

            ? .045

            : workspace ? .20 : .12;

        const heightDepth = mobile

            ? .13

            : workspace ? .52 : .32;

        const distance = mobile

            ? 15

            : workspace ? 60 : 35;

        const angle = mobile

            ? 2

            : workspace ? 13 : 7;

        const scaleX =

            1 - remaining * widthDepth;

        const scaleY =

            1 - remaining * heightDepth;

        const opacity =

            1 - remaining * .65;

        element.style.setProperty(

            "--fluid-progress",

            progress.toFixed(4)

        );

        element.style.setProperty(

            "--fluid-x",

            scaleX.toFixed(4)

        );

        element.style.setProperty(

            "--fluid-y",

            scaleY.toFixed(4)

        );

        element.style.setProperty(

            "--fluid-offset",

            `${remaining * distance}px`

        );

        element.style.setProperty(

            "--fluid-angle",

            `${remaining * -angle}deg`

        );

        element.style.setProperty(

            "--fluid-opacity",

            opacity.toFixed(4)

        );

    }


    // Initial state is set before interaction begins.

    targets.forEach(element => {

        element.classList.add("scroll-fluid");

        const progress = calculateProgress(element);

        states.set(element, {

            current: progress,

            target: progress

        });

        paint(element, progress);

    });


    // Render only surfaces near the visible viewport.

    if ("IntersectionObserver" in window) {

        const observer = new IntersectionObserver(

            entries => {

                entries.forEach(entry => {

                    if (entry.isIntersecting) {

                        nearby.add(entry.target);

                    } else {

                        nearby.delete(entry.target);

                        const state = states.get(entry.target);

                        if (state) {

                            const progress = calculateProgress(

                                entry.target

                            );

                            state.current = progress;

                            state.target = progress;

                            paint(entry.target, progress);

                        }

                    }

                });

                requestUpdate();

            },

            {

                rootMargin: "350px 0px 350px 0px",

                threshold: 0

            }

        );

        targets.forEach(element => {

            observer.observe(element);

        });

    }


    // Time-based interpolation creates fluid inertia
    // on both standard and high-refresh-rate displays.

    function animate(now) {

        frame = null;

        const dt = previousTime

            ? Math.min((now - previousTime) / 1000, .05)

            : 1 / 60;

        previousTime = now;

        let moving = false;

        const updates = [];

        // Read layout values before writing styles.

        nearby.forEach(element => {

            const state = states.get(element);

            if (!state) return;

            state.target = calculateProgress(element);

            const smoothing =

                1 - Math.exp(-dt * 8);

            state.current +=

                (state.target - state.current)

                * smoothing;

            if (

                Math.abs(state.target - state.current)

                < .001

            ) {

                state.current = state.target;

            } else {

                moving = true;

            }

            updates.push([element, state.current]);

        });

        updates.forEach(([element, progress]) => {

            paint(element, progress);

        });

        if (moving) {

            frame = requestAnimationFrame(animate);

        } else {

            previousTime = 0;

        }

    }

    function requestUpdate() {

        if (frame === null && !reduce.matches) {

            frame = requestAnimationFrame(animate);

        }

    }

    window.addEventListener(

        "scroll",

        requestUpdate,

        { passive: true }

    );

    window.addEventListener(

        "resize",

        requestUpdate,

        { passive: true }

    );

    document.addEventListener(

        "focusin",

        requestUpdate

    );

    document.addEventListener(

        "focusout",

        requestUpdate

    );

    dialog?.addEventListener(

        "close",

        requestUpdate

    );

    document.querySelectorAll("details").forEach(item => {

        item.addEventListener("toggle", requestUpdate);

    });

    document.querySelectorAll(".tab-button").forEach(button => {

        button.addEventListener("click", () => {

            setTimeout(requestUpdate, 300);

        });

    });

    if ("ResizeObserver" in window) {

        const layoutObserver = new ResizeObserver(

            requestUpdate

        );

        layoutObserver.observe(document.body);

    }

    reduce.addEventListener?.("change", event => {

        if (event.matches) {

            if (frame !== null) {

                cancelAnimationFrame(frame);

                frame = null;

            }

            targets.forEach(element => {

                paint(element, 1);

            });

        } else {

            requestUpdate();

        }

    });

    requestUpdate();

    console.info(

        "ExamScope Scroll Linked Experience initialized."

    );

});





/* ========== AI BUBBLE BURST ENGINE ========== */

document.addEventListener("DOMContentLoaded", () => {

    const trigger = document.getElementById(
        "atlasLiveTrigger"
    );

    if (!trigger) return;

    const reducedMotion = matchMedia(
        "(prefers-reduced-motion: reduce)"
    );

    const DURATION = 5000;

    let particles = [];

    let layer = null;

    let frame = null;

    let started = 0;

    let lastFrame = 0;

    let centerX = 0;
    let centerY = 0;

    let targetX = 0;
    let targetY = 0;


    function random(min, max) {

        return min + Math.random() * (max - min);

    }


    function clamp(value, min, max) {

        return Math.max(min, Math.min(max, value));

    }


    // Remove every bubble after the experience ends.

    function cleanup() {

        if (frame !== null) {

            cancelAnimationFrame(frame);

            frame = null;

        }

        particles = [];

        layer?.remove();

        layer = null;

    }


    // =============================================
    // CREATE INTERACTIVE GLASS BUBBLES
    // =============================================

    function createBubble(index, count) {

        const bubble = document.createElement("div");

        bubble.className = "atlas-bubble";

        const mobile = window.innerWidth <= 600;

        const size = random(11, mobile ? 20 : 25);

        bubble.style.width = `${size}px`;
        bubble.style.height = `${size}px`;

        bubble.style.left = "0px";
        bubble.style.top = "0px";

        bubble.style.opacity = "0";

        bubble.style.setProperty(
            "--bubble-hue",
            random(175, 285)
        );

        layer.appendChild(bubble);

        const particle = {

            element: bubble,

            angle: index * Math.PI * 2 / count,

            radius: random(
                mobile ? 22 : 30,
                mobile ? 48 : 70
            ),

            speed: random(.45, .95),

            phase: random(0, Math.PI * 2),

            x: centerX,

            y: centerY,

            followSpeed: random(7, 12),

            popped: false

        };

        particles.push(particle);


        // Pop the bubble at its current position.

        bubble.addEventListener("click", event => {

            event.stopPropagation();

            if (particle.popped) return;

            particle.popped = true;

            bubble.style.pointerEvents = "none";

            const transform = bubble.style.transform;

            if (!bubble.animate) {

                bubble.remove();

                return;

            }

            const pop = bubble.animate([

                {

                    transform,

                    opacity: bubble.style.opacity

                },

                {

                    transform: transform + " scale(1.7)",

                    opacity: 0

                }

            ], {

                duration: 190,

                easing: "ease-out",

                fill: "forwards"

            });

            pop.onfinish = () => bubble.remove();

        });

    }


    // =============================================
    // SMOOTH CURSOR ORBIT PHYSICS
    // =============================================

    function animate(now) {

        frame = null;

        const elapsed = now - started;

        if (

            elapsed >= DURATION

            || reducedMotion.matches

            || particles.every(p => p.popped)

        ) {

            cleanup();

            return;

        }

        const dt = Math.min(
            (now - lastFrame) / 1000,
            .05
        );

        lastFrame = now;

        const time = elapsed / 1000;


        // Inertia: no abrupt cursor jumps.

        const smoothing = 1 - Math.exp(-dt * 9);

        centerX +=

            (targetX - centerX) * smoothing;

        centerY +=

            (targetY - centerY) * smoothing;


        // Gentle bubble release.

        const entrance = clamp(elapsed / 550, 0, 1);

        const expansion =

            entrance * entrance * (3 - 2 * entrance);


        // Dissolve during the final second.

        const fade = clamp(
            (DURATION - elapsed) / 1000,
            0,
            1
        );


        for (const p of particles) {

            if (p.popped) continue;


            // Each bubble has a different orbit.

            const angle = p.angle + time * p.speed;

            const radius = p.radius * expansion;

            const wobble = Math.sin(
                time * 2.3 + p.phase
            ) * 7;

            const desiredX = centerX +

                Math.cos(angle) * radius;

            const desiredY = centerY +

                Math.sin(angle) * radius * .78

                + wobble * expansion;


            // Independent inertia creates a soft trail.

            const follow =

                1 - Math.exp(-dt * p.followSpeed);

            p.x += (desiredX - p.x) * follow;

            p.y += (desiredY - p.y) * follow;


            // Keep bubbles inside the visible screen.

            const x = clamp(
                p.x,
                12,
                Math.max(12, window.innerWidth - 12)
            );

            const y = clamp(
                p.y,
                12,
                Math.max(12, window.innerHeight - 12)
            );


            // Simulate changing 3D depth.

            const depth =

                .88 + Math.sin(angle) * .12;

            const scale =

                (.15 + expansion * .85) * depth;


            p.element.style.transform =

                `translate3d(${x}px,${y}px,0)
                 translate(-50%,-50%)
                 scale(${scale})`;

            p.element.style.opacity =

                expansion * fade * .95;

        }

        frame = requestAnimationFrame(animate);

    }


    // =============================================
    // FOLLOW CURSOR ACROSS THE ENTIRE WEBSITE
    // =============================================

    window.addEventListener("pointermove", event => {

        if (!layer) return;

        targetX = event.clientX;

        targetY = event.clientY;

    }, { passive: true });


    // Touchscreen support.

    window.addEventListener("pointerdown", event => {

        if (

            !layer

            || event.pointerType !== "touch"

            || trigger.contains(event.target)

            || event.target.closest(".atlas-bubble")

        ) return;

        targetX = event.clientX;

        targetY = event.clientY;

    }, { passive: true });


    // =============================================
    // START THE FIVE-SECOND EXPERIENCE
    // =============================================

    trigger.addEventListener("click", () => {

        if (reducedMotion.matches) return;

        cleanup();

        const rect = trigger.getBoundingClientRect();

        centerX = targetX =

            rect.left + rect.width / 2;

        centerY = targetY =

            rect.top + rect.height / 2;

        layer = document.createElement("div");

        layer.className = "atlas-bubble-layer";

        layer.setAttribute("aria-hidden", "true");

        document.body.appendChild(layer);

        const count = window.innerWidth <= 600
            ? 9
            : 12;

        for (let i = 0; i < count; i++) {

            createBubble(i, count);

        }

        started = performance.now();

        lastFrame = started;

        frame = requestAnimationFrame(animate);

    });


    // Stop rendering when the tab is hidden.

    document.addEventListener(
        "visibilitychange",
        () => {

            if (document.hidden) cleanup();

        }
    );

    reducedMotion.addEventListener?.(
        "change",
        event => {

            if (event.matches) cleanup();

        }
    );

    window.addEventListener("pagehide", cleanup);

    console.info(
        "ExamScope Cursor Orbit Engine initialized."
    );

});



/* ========== DIRECT PDF DOWNLOAD ENGINE ========== */

document.addEventListener("DOMContentLoaded", () => {

    const form = document.getElementById(
        "pdfDownloadForm"
    );

    const button = document.getElementById(
        "downloadPdfButton"
    );

    const label = document.getElementById(
        "downloadPdfLabel"
    );

    const status = document.getElementById(
        "pdfDownloadStatus"
    );

    if (!form || !button || !label || !status) {

        return;

    }

    let downloading = false;

    form.addEventListener("submit", async event => {

        // iOS native PDF download compatibility
        const isIOS =
            /iPad|iPhone|iPod/.test(navigator.userAgent) ||
            (
                navigator.platform === "MacIntel" &&
                navigator.maxTouchPoints > 1
            );

        if (isIOS) {
            status.textContent =
                "If the PDF opens in Safari, use Share > Save to Files.";

            form.target = "_blank";
            return;
        }

        event.preventDefault();

        if (downloading) return;

        downloading = true;

        button.disabled = true;

        label.textContent = "Generating report...";

        status.textContent = (
            "Preparing your academic analysis PDF."
        );

        try {

            const response = await fetch(

                form.action,

                {

                    method: "POST",

                    body: new FormData(form),

                    cache: "no-store",

                    credentials: "same-origin"

                }

            );

            if (!response.ok) {

                const error = await response.json()

                    .catch(() => ({}));

                throw new Error(

                    error.error

                    || "Unable to download report."

                );

            }

            const contentType =

                response.headers.get("Content-Type")

                || "";

            if (!contentType.includes("application/pdf")) {

                throw new Error(

                    "The server did not return a PDF."

                );

            }

            const blob = await response.blob();

            const url = URL.createObjectURL(blob);

            const disposition =

                response.headers.get("Content-Disposition")

                || "";

            const match = disposition.match(

                /filename="?([A-Za-z0-9_.-]+)"?/i

            );

            const link = document.createElement("a");

            link.href = url;

            link.download = match

                ? match[1]

                : "ExamScope_Analysis_Report.pdf";

            document.body.appendChild(link);

            link.click();

            link.remove();

            setTimeout(

                () => URL.revokeObjectURL(url),

                30000

            );

            status.textContent = (

                "Report ready. Download initiated."

            );

        } catch (error) {

            status.textContent = error.message;

        } finally {

            downloading = false;

            button.disabled = false;

            label.textContent = "Download PDF Report";

        }

    });

});

