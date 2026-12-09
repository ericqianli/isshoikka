/**
 * Copyright 2015-present Isshoikka. All Rights Reserved.
 *
 */

import IsshoikkaImage from "../entities/IsshoikkaImage";
import LoadingIndicator from "./LoadingIndicator";
import React, { Component } from "react";
import ReactDOM from "react-dom";

const classNames = require("classnames");

export type Point = {
    x: number;
    y: number;
};

export type Dimension = {
    width: number;
    height: number;
};

export type Layout = "horizontal" | "vertical";

type State = {
    zoomRatio: number;
    position: Point;
    mouseDown: boolean;
    mouseIn: boolean;
    layout: Layout;
    initialImageSize: Dimension;
    imageSwitching: boolean;
};

// the bleeding prop overflows the mask slightly outside the fan, to hack the
// weird phantom subpixel background overflow bug in Windows.
type Props = {
    image: IsshoikkaImage | null;
    dimension: Dimension;
    bleeding: number;
    maskLoaded: boolean;
    positionOffset: Point;
    defaultZoom: number | null;
};

const MIN_ZOOM_RATIO: number = 0.92;
const MAX_ZOOM_RATIO: number = 3.0;
const ZOOM_STEP: number = 0.005;

// Opening the dev server with ?tune (e.g. localhost:3000/?tune#38) shows the
// current zoom and pan as an arrangement config to paste into
// arrangements.json, for setting an arrangement's resting view by hand.
const TUNE_MODE: boolean =
    process.env.NODE_ENV === "development" &&
    /(^|[?&])tune(=|&|$)/.test(window.location.search.slice(1));

class Fan extends Component<Props, State> {
    _startMousePosition: Point = { x: 0, y: 0 };
    _startImagePosition: Point = { x: 0, y: 0 };

    _timeoutID: NodeJS.Timeout | null = null;

    // Touch gestures on phones. The listeners are attached natively with
    // passive: false (React's are passive), so a pinch or swipe that starts on
    // the photo zooms or pans the photo inside the fan instead of the page.
    _maskRef = React.createRef<HTMLDivElement>();
    _pinchStartDistance: number = 0;
    _pinchStartZoomRatio: number = MIN_ZOOM_RATIO;
    _pinchStartPosition: Point = { x: 0, y: 0 };
    _pinchStartMidpoint: Point = { x: 0, y: 0 };
    // One-finger drag: moves the photo while it can move, and hands whatever
    // vertical motion the photo cannot take to the page, so the page scrolls
    // once the photo reaches its edge (or at rest, when it cannot move).
    _touchPanning: boolean = false;
    _lastTouchPoint: Point = { x: 0, y: 0 };
    _lastTouchTime: number = 0;
    _pageScrollVelocity: number = 0; // px per ms, page scroll direction
    _momentumFrame: number | null = null;

    static defaultProps = {
        positionOffset: { x: 0.5, y: 0.5 },
        defaultZoom: null,
        bleeding: 1,
    };

    constructor(props: Props) {
        super(props);
        this.state = {
            zoomRatio: MIN_ZOOM_RATIO,
            position: {
                x: 0,
                y: 0,
            },
            mouseDown: false,
            mouseIn: false,
            layout: "vertical",
            initialImageSize: { width: 0, height: 0 },
            imageSwitching: true,
        };
    }

    componentWillReceiveProps(nextProps: Props) {
        let nextState = this._getStateFromProps(nextProps);

        if (!this._isImageUnchanged(this.props.image, nextProps.image, false)) {
            if (this._timeoutID) {
                clearTimeout(this._timeoutID);
            }
        }

        // when first load, wait for the later between image load and mask load
        if (
            (nextState.imageSwitching && this.props.maskLoaded) ||
            (this.props.image && !this.props.maskLoaded && nextProps.maskLoaded)
        ) {
            this._timeoutID = setTimeout(
                () => this.setState({ imageSwitching: false }),
                10
            );
        }

        this.setState(nextState);
    }

    componentDidMount() {
        const mask = this._maskRef.current;
        if (mask == null) {
            return;
        }
        const options = { passive: false };
        mask.addEventListener("touchstart", this._onTouchStart, options);
        mask.addEventListener("touchmove", this._onTouchMove, options);
        mask.addEventListener("touchend", this._onTouchEnd, options);
        mask.addEventListener("touchcancel", this._onTouchEnd, options);
        // iOS Safari fires its own pinch events; stop them zooming the page.
        mask.addEventListener("gesturestart", this._preventDefault, options);
        mask.addEventListener("gesturechange", this._preventDefault, options);
    }

    componentWillUnmount() {
        const mask = this._maskRef.current;
        if (mask == null) {
            return;
        }
        mask.removeEventListener("touchstart", this._onTouchStart);
        mask.removeEventListener("touchmove", this._onTouchMove);
        mask.removeEventListener("touchend", this._onTouchEnd);
        mask.removeEventListener("touchcancel", this._onTouchEnd);
        mask.removeEventListener("gesturestart", this._preventDefault);
        mask.removeEventListener("gesturechange", this._preventDefault);
        this._stopPageMomentum();
    }

    shouldComponentUpdate(nextProps: Object, nextState: Object): boolean {
        // TODO: optimize
        return true;
    }

    _isImageUnchanged(
        image: IsshoikkaImage | null,
        nextImage: IsshoikkaImage | null,
        strict: boolean
    ): boolean {
        return (
            (image == null && nextImage == null) ||
            (image != null &&
                nextImage != null &&
                image.getArrangementID() == nextImage.getArrangementID() &&
                (!strict || image.getQuality() == nextImage.getQuality()))
        );
    }

    _getStateFromProps(props: Props): State {
        const imageSwitching = this._isImageSwitching(
            this.props.image,
            props.image
        );
        const layout = this._getLayout(props.image, props.dimension);
        const initialImageSize = this._getInitialImageSize(
            props.image,
            layout,
            props.dimension
        );
        const restingZoom = this._getRestingZoom(props);
        let position = this._getInitialPosition(
            props.image,
            initialImageSize,
            props.dimension,
            props.positionOffset,
            restingZoom
        );
        const size = {
            width: initialImageSize.width * restingZoom,
            height: initialImageSize.height * restingZoom,
        };
        position = this._constrainPosition(position, size, props.dimension);

        // Same arrangement: keep the reader's zoom and pan. Phones resize the
        // viewport whenever the address bar shows or hides (a tap or a page
        // scroll), which re-renders with a new dimension; scale the current
        // position to the new size rather than snapping back to rest.
        if (
            this.props.image != null &&
            props.image != null &&
            this.props.image.getArrangementID() ===
                props.image.getArrangementID()
        ) {
            const previousWidth = this.state.initialImageSize.width;
            const scale =
                previousWidth > 0 ? initialImageSize.width / previousWidth : 1;
            const keptPosition = this._constrainPosition(
                {
                    x: this.state.position.x * scale,
                    y: this.state.position.y * scale,
                },
                {
                    width: initialImageSize.width * this.state.zoomRatio,
                    height: initialImageSize.height * this.state.zoomRatio,
                },
                props.dimension
            );
            return {
                ...this.state,
                position: keptPosition,
                layout,
                initialImageSize,
                imageSwitching,
            };
        }
        return {
            ...this.state,
            zoomRatio: restingZoom,
            position,
            layout,
            initialImageSize,
            imageSwitching,
        };
    }

    _getLayout(image: IsshoikkaImage | null, dimension: Dimension): Layout {
        if (image == null) {
            return "vertical";
        }
        const imageDimension = image.getDimension();
        const containerDimension = dimension;
        const imageRatio = imageDimension.height / imageDimension.width;
        const containerRatio =
            containerDimension.height / containerDimension.width;
        return imageRatio > containerRatio ? "vertical" : "horizontal";
    }

    _getInitialImageSize(
        image: IsshoikkaImage | null,
        layout: Layout,
        dimension: Dimension
    ): Dimension {
        if (image == null) {
            return {
                width: 0,
                height: 0,
            };
        }
        const imageDimension = image.getDimension();
        if (layout == "vertical") {
            return {
                width: dimension.width,
                height:
                    (dimension.width * imageDimension.height) /
                    imageDimension.width,
            };
        } else {
            // horizontal
            return {
                width:
                    (dimension.height * imageDimension.width) /
                    imageDimension.height,
                height: dimension.height,
            };
        }
    }

    _getRestingZoom(props: Props): number {
        const zoom = props.defaultZoom;
        if (zoom == null) {
            return MIN_ZOOM_RATIO;
        }
        return Math.min(MAX_ZOOM_RATIO, Math.max(MIN_ZOOM_RATIO, zoom));
    }

    // The offset is the fraction of (container - photo) the photo is shifted
    // by, per axis: the same formula as CSS percentage background-position,
    // which GalleryFan relies on to frame the photo identically.
    _getInitialPosition(
        image: IsshoikkaImage | null,
        initialImageDimension: Dimension,
        containerDimension: Dimension,
        positionOffset: Point,
        zoomRatio: number
    ): Point {
        if (image == null) {
            return {
                x: 0,
                y: 0,
            };
        }
        return {
            x:
                (containerDimension.width -
                    initialImageDimension.width * zoomRatio) *
                positionOffset.x,
            y:
                (containerDimension.height -
                    initialImageDimension.height * zoomRatio) *
                positionOffset.y,
        };
    }

    _isImageSwitching(
        image: IsshoikkaImage | null,
        nextImage: IsshoikkaImage | null
    ): boolean {
        if (nextImage == null) {
            return false;
        }
        return (
            image == null ||
            image.getArrangementID() != nextImage.getArrangementID()
        );
    }

    _onMouseDown(event: React.MouseEvent<HTMLDivElement, MouseEvent>) {
        const startPosition = {
            x: event.clientX,
            y: event.clientY,
        };
        this._startMoving(startPosition);
    }

    _preventDefault = (event: Event) => {
        event.preventDefault();
    };

    _getTouchPoint(touch: Touch): Point {
        return { x: touch.clientX, y: touch.clientY };
    }

    _beginTouchGesture(touches: TouchList) {
        if (touches.length >= 2) {
            const a = this._getTouchPoint(touches[0]);
            const b = this._getTouchPoint(touches[1]);
            this._pinchStartDistance = Math.max(
                1,
                Math.hypot(a.x - b.x, a.y - b.y)
            );
            this._pinchStartZoomRatio = this.state.zoomRatio;
            this._pinchStartPosition = this.state.position;
            this._pinchStartMidpoint = {
                x: (a.x + b.x) / 2,
                y: (a.y + b.y) / 2,
            };
            this.setState({ mouseDown: false });
            this._touchPanning = false;
        } else if (touches.length === 1) {
            this._touchPanning = true;
            this._lastTouchPoint = this._getTouchPoint(touches[0]);
            this._lastTouchTime = performance.now();
            this._pageScrollVelocity = 0;
        } else {
            this._touchPanning = false;
        }
    }

    _onTouchPan(point: Point) {
        const now = performance.now();
        const elapsed = Math.max(1, now - this._lastTouchTime);
        const delta = {
            x: point.x - this._lastTouchPoint.x,
            y: point.y - this._lastTouchPoint.y,
        };
        this._lastTouchPoint = point;
        this._lastTouchTime = now;

        const desired = {
            x: this.state.position.x + delta.x,
            y: this.state.position.y + delta.y,
        };
        const size = {
            width: this.state.zoomRatio * this.state.initialImageSize.width,
            height: this.state.zoomRatio * this.state.initialImageSize.height,
        };
        const actual = this._constrainPosition(
            desired,
            size,
            this.props.dimension
        );
        if (
            actual.x !== this.state.position.x ||
            actual.y !== this.state.position.y
        ) {
            this.setState({ position: actual });
        }

        // Swiping up past the photo's bottom edge scrolls the page down, and
        // the other way round, like a scroll area nested in the page.
        const pageScroll = -(desired.y - actual.y);
        if (pageScroll !== 0) {
            window.scrollBy(0, pageScroll);
        }
        const velocity = pageScroll / elapsed;
        this._pageScrollVelocity =
            0.8 * velocity + 0.2 * this._pageScrollVelocity;
    }

    // Lets a flick that was scrolling the page coast and slow down, as the
    // page's own scrolling would.
    _startPageMomentum() {
        let velocity = this._pageScrollVelocity;
        if (
            Math.abs(velocity) < 0.1 ||
            performance.now() - this._lastTouchTime > 100
        ) {
            return;
        }
        let last = performance.now();
        const step = (time: number) => {
            const elapsed = Math.min(50, time - last);
            last = time;
            window.scrollBy(0, velocity * elapsed);
            velocity *= Math.pow(0.95, elapsed / 16);
            this._momentumFrame =
                Math.abs(velocity) > 0.02 ? requestAnimationFrame(step) : null;
        };
        this._momentumFrame = requestAnimationFrame(step);
    }

    _stopPageMomentum() {
        if (this._momentumFrame != null) {
            cancelAnimationFrame(this._momentumFrame);
            this._momentumFrame = null;
        }
    }

    _onTouchStart = (event: TouchEvent) => {
        event.preventDefault();
        this._stopPageMomentum();
        this._beginTouchGesture(event.touches);
    };

    _onTouchEnd = (event: TouchEvent) => {
        event.preventDefault();
        if (event.touches.length === 0 && this._touchPanning) {
            this._startPageMomentum();
        }
        // Lifting one finger of a pinch carries on as a pan from the
        // remaining finger, without a jump.
        this._beginTouchGesture(event.touches);
    };

    _onTouchMove = (event: TouchEvent) => {
        event.preventDefault();
        if (event.touches.length >= 2) {
            this._onPinch(
                this._getTouchPoint(event.touches[0]),
                this._getTouchPoint(event.touches[1])
            );
        } else if (event.touches.length === 1 && this._touchPanning) {
            this._onTouchPan(this._getTouchPoint(event.touches[0]));
        }
    };

    // Zooms about the fingers' midpoint: the spot of the photo that was under
    // the midpoint when the pinch began stays under it, so moving both
    // fingers also pans.
    _onPinch(a: Point, b: Point) {
        const fan = document.getElementById("fan");
        if (fan == null) {
            return;
        }
        const rect = fan.getBoundingClientRect();
        const distance = Math.hypot(a.x - b.x, a.y - b.y);
        let nextZoomRatio =
            (this._pinchStartZoomRatio * distance) / this._pinchStartDistance;
        nextZoomRatio = Math.min(
            MAX_ZOOM_RATIO,
            Math.max(MIN_ZOOM_RATIO, nextZoomRatio)
        );
        const scale = nextZoomRatio / this._pinchStartZoomRatio;
        const startOffset = {
            x:
                this._pinchStartMidpoint.x -
                rect.left -
                this._pinchStartPosition.x,
            y:
                this._pinchStartMidpoint.y -
                rect.top -
                this._pinchStartPosition.y,
        };
        const midpoint = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
        const nextPosition = {
            x: midpoint.x - rect.left - startOffset.x * scale,
            y: midpoint.y - rect.top - startOffset.y * scale,
        };
        const nextSize = {
            width: nextZoomRatio * this.state.initialImageSize.width,
            height: nextZoomRatio * this.state.initialImageSize.height,
        };
        this.setState({
            zoomRatio: nextZoomRatio,
            position: this._constrainPosition(
                nextPosition,
                nextSize,
                this.props.dimension
            ),
        });
    }

    _startMoving(startPosition: Point) {
        this._startMousePosition = startPosition;
        this._startImagePosition = this.state.position;
        this.setState({
            mouseDown: true,
        });
    }

    _onMouseUp(_event: React.MouseEvent<HTMLDivElement, MouseEvent>) {
        this.setState({
            mouseDown: false,
        });
    }

    _onMouseMove(event: React.MouseEvent<HTMLDivElement, MouseEvent>) {
        if (!this.state.mouseDown) {
            return;
        }
        event.preventDefault();
        event.stopPropagation();
        const nextPosition = {
            x: event.clientX,
            y: event.clientY,
        };
        this._onMoving(nextPosition);
    }

    _onMoving(nextPosition: Point) {
        const position = {
            x:
                this._startImagePosition.x +
                nextPosition.x -
                this._startMousePosition.x,
            y:
                this._startImagePosition.y +
                nextPosition.y -
                this._startMousePosition.y,
        };

        const size = {
            width: this.state.zoomRatio * this.state.initialImageSize.width,
            height: this.state.zoomRatio * this.state.initialImageSize.height,
        };

        const nextImagePosition = this._constrainPosition(
            position,
            size,
            this.props.dimension
        );

        this.setState({
            position: nextImagePosition,
        });
    }

    _getMinPosition(dimension: Dimension): Point {
        return {
            x: (dimension.width * (1 - MIN_ZOOM_RATIO)) / 2,
            y: (dimension.height * (1 - MIN_ZOOM_RATIO)) / 2,
        };
    }

    _getMaxPosition(dimension: Dimension): Point {
        return {
            x: (dimension.width * (1 + MIN_ZOOM_RATIO)) / 2,
            y: (dimension.height * (1 + MIN_ZOOM_RATIO)) / 2,
        };
    }

    _constrainPosition(
        position: Point,
        size: Dimension,
        dimension: Dimension
    ): Point {
        const lowerBound = this._getMinPosition(dimension);
        const upperBound = this._getMaxPosition(dimension);
        return {
            x: this._constraint(
                position.x,
                size.width,
                lowerBound.x,
                upperBound.x
            ),
            y: this._constraint(
                position.y,
                size.height,
                lowerBound.y,
                upperBound.y
            ),
        };
    }

    _constraint(
        x: number,
        size: number,
        lowerBound: number,
        upperBound: number
    ): number {
        if (x > lowerBound) {
            return lowerBound;
        }
        if (x + size < upperBound) {
            return upperBound - size;
        }
        return x;
    }

    onWheel(event: React.WheelEvent<HTMLDivElement>) {
        event.preventDefault();
        event.stopPropagation();
        if (
            (this.state.zoomRatio >= MAX_ZOOM_RATIO && event.deltaY > 0) ||
            (this.state.zoomRatio <= MIN_ZOOM_RATIO && event.deltaY < 0)
        ) {
            return;
        }
        let nextZoomRatio =
            this.state.zoomRatio + Math.round(event.deltaY) * ZOOM_STEP;
        if (nextZoomRatio < MIN_ZOOM_RATIO) {
            nextZoomRatio = MIN_ZOOM_RATIO;
        }
        if (nextZoomRatio > MAX_ZOOM_RATIO) {
            nextZoomRatio = MAX_ZOOM_RATIO;
        }

        const fan = document.getElementById("fan");
        if (fan == null) {
            return;
        }
        const boundingClientRect = fan.getBoundingClientRect();

        const offset = {
            x: event.clientX - boundingClientRect.left - this.state.position.x,
            y: event.clientY - boundingClientRect.top - this.state.position.y,
        };

        let nextPosition = this._getNextPosition(
            this.state.position,
            this.state.zoomRatio,
            nextZoomRatio,
            offset
        );

        const nextSize = {
            width: nextZoomRatio * this.state.initialImageSize.width,
            height: nextZoomRatio * this.state.initialImageSize.height,
        };

        nextPosition = this._constrainPosition(
            nextPosition,
            nextSize,
            this.props.dimension
        );

        this.setState({
            zoomRatio: nextZoomRatio,
            position: nextPosition,
        });
    }

    _getNextPosition(
        prevPosition: Point,
        prevRatio: number,
        nextRatio: number,
        offset: Point
    ): Point {
        return {
            x:
                prevPosition.x +
                ((prevRatio - nextRatio) * offset.x) / prevRatio,
            y:
                prevPosition.y +
                ((prevRatio - nextRatio) * offset.y) / prevRatio,
        };
    }

    _getStyle(): Object {
        const height = this.props.dimension.height;
        const width = this.props.dimension.width;
        if (this.props.image && !this.state.imageSwitching) {
            return {
                backgroundImage: "url(" + this.props.image.getUrl() + ")",
                backgroundSize:
                    // (this.state.layout == "horizontal" && "auto ") +
                    (this.state.layout === "horizontal" ? "auto " : "") +
                    this.state.zoomRatio * 100 +
                    "%",
                backgroundPosition:
                    this.state.position.x +
                    "px " +
                    this.state.position.y +
                    "px",
                cursor: this.state.mouseIn ? "move" : "default",
                minWidth: width + "px",
                height: height + "px",
                width: width + "px",
            };
        }
        return {
            height: height + "px",
            width: width + "px",
            backgroundImage: "none",
        };
    }

    // Inverse of _getInitialPosition for the current view.
    _getTuneConfig(): string {
        const round = (value: number) => Math.round(value * 1000) / 1000;
        const offset = (container: number, size: number, position: number) => {
            const room = container - size;
            return Math.abs(room) < 0.5 ? 0.5 : round(position / room);
        };
        const zoom = this.state.zoomRatio;
        const size = this.state.initialImageSize;
        return JSON.stringify({
            offsetX: offset(
                this.props.dimension.width,
                size.width * zoom,
                this.state.position.x
            ),
            offsetY: offset(
                this.props.dimension.height,
                size.height * zoom,
                this.state.position.y
            ),
            zoom: round(zoom),
        });
    }

    _getTuneReadout() {
        if (!TUNE_MODE || this.props.image == null) {
            return null;
        }
        return ReactDOM.createPortal(
            <div
                style={{
                    position: "fixed",
                    left: "8px",
                    bottom: "8px",
                    zIndex: 1000,
                    padding: "6px 8px",
                    background: "rgba(0, 0, 0, 0.75)",
                    color: "#fff",
                    font: "12px/1.4 monospace",
                    userSelect: "text",
                    WebkitUserSelect: "text",
                }}
            >
                #{this.props.image.getArrangementID()} {this._getTuneConfig()}
            </div>,
            document.body
        );
    }

    _getLoadingIndicator() {
        if (this.props.image != null) {
            return null;
        }
        return <LoadingIndicator />;
    }

    render() {
        const height = this.props.dimension.height;
        const width = this.props.dimension.width;
        const bleeding = this.props.bleeding;
        return (
            <div
                id="fan"
                className={classNames({
                    fadein: !this.state.imageSwitching,
                })}
                style={this._getStyle()}
            >
                <div
                    id="mask"
                    ref={this._maskRef}
                    className={classNames("middle")}
                    style={{
                        touchAction: "none",
                        position: "relative",
                        top: -bleeding + "px",
                        left: -bleeding + "px",
                        cursor: this.state.mouseIn ? "move" : "default",
                        height: height + 2 * bleeding + "px",
                        width: width + 2 * bleeding + "px",
                    }}
                    onWheel={this.onWheel.bind(this)}
                    onMouseEnter={() => this.setState({ mouseIn: true })}
                    onMouseLeave={() =>
                        this.setState({
                            mouseIn: false,
                            mouseDown: false,
                        })
                    }
                    onMouseDown={this._onMouseDown.bind(this)}
                    onMouseMove={this._onMouseMove.bind(this)}
                    onMouseUp={this._onMouseUp.bind(this)}
                >
                    {this._getLoadingIndicator()}
                </div>
                {this._getTuneReadout()}
            </div>
        );
    }
}

export default Fan;
