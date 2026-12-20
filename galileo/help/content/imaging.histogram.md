# Histogram

How the preview is stretched, and the distribution of pixel brightness in the frame: dark on the left, bright on the right. Modelled on Siril's Histogram Transformation. It changes only what you see — the raw frame, its statistics and every saved file are unaffected. A spike pressed against the right edge means saturation (shorten the exposure); one hugging the left edge means the exposure is too short or the gain too low to rise above the noise.

## Show

**Input** draws the histogram of the frame as captured (after debayering and dark subtraction), with the transfer curve and the three handles. **Stretched** draws the histogram of the preview as it is now displayed.

## R G B

For a colour frame: which channels are drawn and listed, and which ones an edit of Shadows, Midtones or Highlights changes. With all three off, all are used.

## Log scale

Draws counts on a logarithmic scale, so sparse stars stay visible beside the tall sky-background peak.

## Grid

Draws a grid at tenths of each axis.

## Curve

Draws the transfer curve: input brightness across, displayed brightness up.

## Histogram plot

Drag the three triangles underneath: black is **Shadows**, grey is **Midtones**, white is **Highlights**. Drag the plot itself to pan when zoomed, and use the mouse wheel to zoom about the pointer.

## Readout

The value under the pointer (0–1 of the camera's range, with the raw value in brackets) and how many pixels of each channel are there.

## Zoom

Magnifies the horizontal axis around the Midtones handle, up to 64 times. Deep-sky frames keep most of their pixels in a narrow band at the left, so zoom in to set the points accurately.

## Stretch

How bright the sky background is made, using Siril's autostretch: the shadows point is set just below the background (2.8 times the noise under the median) and the midtones bring the background to the chosen brightness. 0 is darkest and 100 is mid-grey. Each new frame is stretched afresh. Moving this slider replaces any points set by hand.

## Shadows

The input value shown as black; everything below it is clipped. 0 to 1 of the camera's full range. Setting it by hand turns off the automatic stretch, and your points are then kept for the following frames.

## Midtones

The midtone balance between Shadows and Highlights. Below 0.5 brightens faint detail, above 0.5 darkens it, and 0.5 is linear. Setting it by hand turns off the automatic stretch.

## Highlights

The input value shown as white; everything above it is clipped. Setting it by hand turns off the automatic stretch.

## Clipped

The percentage of pixels the current points make pure black and pure white.

## Statistics

Median, mean, noise (from the median absolute deviation), minimum and maximum of each channel, in raw values.

## Linked channels

Ticked, the automatic stretch treats a colour frame's three channels alike, keeping its colour. Unticked (the default), each is stretched on its own, which balances the background.

## Autostretch

Returns to the automatic stretch at its default strength.

## Linear

No stretch: Shadows 0, Midtones 0.5, Highlights 1, showing the data as it is.

## Close

Closes the window. The stretch stays in effect.
