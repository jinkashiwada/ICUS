# Kamishizu calibration record

Text S6.6 of the Supporting Information of the accompanying article refers to this record. Sections R.1–R.4 and Tables R1–R3 are numbered within this record. References numbered S point to that Supporting Information. Main-text sections, equations, and figures refer to the accompanying article. Works cited in this record are listed at its end.

## R.1 Frame registration and selection of a transform.

The first two calibrations used the earlier registration. It used corner features (Shi & Tomasi, 1994) tracked by pyramidal Lucas–Kanade (Lucas & Kanade, 1981) and SIFT matches (Lowe, 2004) in manually defined regions. Transforms were fitted by RANSAC (Fischler & Bolles, 1981). Of 693 frames, 632 were assigned a similarity, 39 a translation and 1 a homography, and 21 were blank.

For the adopted registration, we matched each frame to its reference frame with RoMa v2 (version 2.0.1, base model, Edstedt et al., 2025). We kept matches within the manually defined regions above the waterline and outside rectangles covering the captions. We removed the interior of the water surface identified by SAM 2.1 (Ravi et al., 2024). For four clips we also removed nearby objects identified by applying Depth Anything V2 (Yang et al., 2024) to the reference frame. About 20% of the matches were held out for evaluation. Outliers in the remaining matches were removed with MAGSAC++ (Barath et al., 2020) at a threshold of 5 pixels. Of the MAGSAC++ inliers, we retained those with a symmetric transfer error of at most 6 pixels.

We fitted four transforms to the same inliers (a general homography, a similarity, a camera rotation $\mathbf H=\mathbf K\mathbf R\mathbf K^{-1}$, and a rotation with magnification $s$, $\mathbf H=\mathbf K\,\mathrm{diag}(s,s,1)\,\mathbf R\mathbf K^{-1}$). Here $\mathbf R$ is a rotation and $\mathbf K$ contains the principal point and focal length for registration. The focal length for the last two transforms was estimated from the residuals of the matches over the clip. In pixels of the portrait framing, it was 940, 760, 930 and 820 for RF155, RF230, RF250 and RF380 and 1,060, 890 and 890 for RF440, RF510 and RF670. The vertical principal point used for registration of the unpaired clip RF230 was 1,064 pixels in the published framing, also selected from matching residuals. The residuals in RF590 were weakly sensitive to focal length. These focal lengths describe the image motion used for registration, which can include camera translation, and are distinct from the focal lengths in the calibration (Section 4.4).

We compared the four transforms and the earlier registration using videos rendered with identical interpolation and encoding. The median residual at held-out matches was 3.9 pixels with the earlier registration and 1.0, 2.2, 2.2 and 1.4 pixels for the general homography, similarity, rotation, and rotation with magnification, respectively (660 frames with a fit for all four transforms, excluding reference frames). With the homography, however, the second difference in time of the mapped inspection-line midpoints, a measure of frame-to-frame jitter over the water, increased by a factor of 2.2–5.9 in three clips. The comparison used prespecified criteria: carry over the earlier transform on no more than 5 of the 27 frames with readings, reduce the median displacement of fixed objects near baseline ends, and allow no clip with a median increase of more than 1 pixel. Displacement was measured by cross-correlation in 61 × 61 pixel windows against the reference frame. After the homography comparison, a further criterion was added for comparing the restricted transforms: no inspection line could exceed 1.5 times the earlier jitter. No candidate satisfied all the criteria.

The author then compared the five stabilized videos of each clip side by side with the structural edges read on the reference frame overlaid as fixed lines. The author chose a transform for each clip by visual inspection before seeing the calibration results for the candidates. Six clips use rotation with magnification. RF380, the landscape clip of scene N, uses rotation alone, and RF590 in scene S2 uses a similarity because the image motion gave little information on focal length. The similarity transform is the long-focal-length limit of rotation with magnification. Of the 693 frames, 517 use rotation with magnification, 126 rotation alone and 21 a similarity, including the 4 RF590 frames that retain the earlier transform. Eight frames are reference frames. The 21 unestimated frames (16 in RF250 and 5 in RF380) are blank and were excluded from the analysis.

Table R1 compares the adopted registration with the earlier registration. The residual at held-out matches decreased in all eight clips. On frames used for readings, the displacement at fixed objects decreased in six clips and increased in both clips of scene N. Over all frames it increased in three clips. Jitter at the 13 inspection lines was 0.57–1.28 times that of the earlier registration.

**Table R1.** Comparison of the adopted and earlier registrations (earlier → adopted), in pixels of the published video; the landscape clips are magnified 3.179 times relative to the recording. Held-out matches: median over the frames of the median residual at matches not used for the fit. Fixed objects: median displacement relative to the reference frame in windows near the baseline ends, with the number of windows measured under both registrations. Jitter: root mean square of the second difference in time of the position of the midpoint of each inspection line of the clip.

| Clip (scene) | Transform adopted (frames) | Held-out matches | Fixed objects, frames of reading | Fixed objects, all frames | Jitter |
|----------|--------------------|-----------|--------------|--------------|---------------|
| RF155 (P1) | Rotation with magnification (94) | 6.0 → 2.8 | 32.3 → 9.2 (2) | 6.4 → 8.7 (86) | 14.9 → 12.9 |
| RF230 (S1) | Rotation with magnification (36) | 17.3 → 2.0 | 17.2 → 15.6 (1) | 18.8 → 18.7 (11) | 28.7 → 16.4 |
| RF250 (P2) | Rotation with magnification (92) | 5.2 → 2.0 | 8.5 → 4.1 (5) | 7.5 → 6.2 (87) | 18.7 → 16.3 |
| RF380 (N) | Rotation (126) | 5.0 → 2.4 | 2.6 → 6.5 (4) | 3.3 → 5.3 (215) | 7.8 → 8.8 |
| RF440 (P1) | Rotation with magnification (97) | 2.9 → 0.9 | 0.8 → 0.7 (7) | 2.2 → 1.4 (191) | 5.7–5.8 → 5.4–5.5 |
| RF510 (P2) | Rotation with magnification (84) | 2.2 → 0.5 | 1.6 → 1.2 (9) | 1.8 → 1.3 (106) | 7.0–7.2 → 4.9–5.1 |
| RF590 (S2) | Similarity (17; earlier transform kept in 4) | 1.9 → 0.6 | 2.6 → 1.4 (2) | 2.3 → 1.9 (21) | 5.1–5.4 → 5.7–6.9 |
| RF670 (N) | Rotation with magnification (114) | 2.7 → 1.0 | 1.1 → 2.3 (4) | 2.5 → 3.4 (228) | 2.9 → 2.8 |

## R.2 Calibration record.

The inputs (readings on the frames, baseline endpoints on the aerial photograph and tolerances) and the first calibration were registered on 23 and 25 December 2026. The inspection-line lengths, velocities and camera positions and heights were stored before examination. On 28 December the checks were fixed in an addendum, together with SHA-256 hashes of that day's manuscript draft, the plate readings and the code that evaluated the checks. The author had read the plate corners that day before examining the stored results. The results were then opened once with the fixed code.

The first calibration assigned an endpoint error of 1 pixel to every vertical and horizontal edge. It used separate cameras for the eight clips with a common focal length and linked the heights and horizontal positions around a common height and horizontal center with standard deviations of 0.2 and 2.0 m, respectively. The common height was entered as 1.5 ± 0.2 m, based on a device held by a standing adult (mean shoulder height of young women 1.27 m and mean stature of young men 1.70 m, Kouchi & Mochimaru, 2006). The four fixed checks were (1) the plate ratio (expected ranges in S6.5), (2) camera height from the calibration without an entered height (1.3–1.7 m), (3) camera positions (within the area in Figure 9b), and (4) the order of magnitude of velocity.

The first calibration failed the plate and height checks (Table R2). The four plate ratios were 0.78 and 0.74 in P1 and 0.97 and 0.76 in P2. Three of the four were 0.19–0.24 below the lower limit. Without an entered height, the mean height was 0.90 ± 0.13 m, 0.40 m below the assumed range. The variance factor was 3.03, indicating residuals larger than expected from the assigned reading errors.

**Table R2.** First and final calibrations. Pairs are ordered landscape then portrait. The variance factor is bounded below by 1 for scaling the nominal covariance. The first-calibration velocities use proportional conversion of the original 38 streaks. The R3 column uses a fit over all frames of those streaks (R.3). They differ in both calibration and conversion. For R3, mapping the two streak ends alone gives 1.78–4.18 m/s (median 2.45 m/s). The velocities from the rereading are given in Table S5.

| Quantity | Expected | First calibration | Final calibration (R3) |
|------------------------|--------------|--------------|----------------------------|
| Plate ratio, scene P1 | 0.975–1.045 | 0.78 / 0.74 | 1.00 / 1.00 |
| Plate ratio, scene P2 | 0.975–1.045 | 0.97 / 0.76 | 0.99 / 1.00 |
| Camera height without an entered height (m) | 1.3–1.7 (assumption, abandoned) | 0.90 ± 0.13 | 1.11 ± 0.21 |
| Camera positions inside the area of Figure 9b | 8 of 8 | 8 of 8 | 8 of 8 |
| Focal length of the portrait framing (pixels) | — | 1,267 ± 72 | P1 897 ± 111, P2 1,029 ± 118, N 863 ± 98, S1 1,223 ± 298, S2 1,084 ± 239 |
| Variance factor | 1 | 3.03 | 1.00 |
| Relative standard deviation of the 13 lengths, nominal: median (range) | — | 9.5% (5.8%–14.0%) | 10.4% (5.0%–18.4%) |
| Same, scaled by the residuals | — | 16.5% (10.1%–24.4%) | 10.4% (5.0%–18.4%) |
| Lengths of the 13 inspection lines (m) | — | 1.54–7.64 | 1.57–7.70 |
| Velocities of the 38 streaks (m/s): range (median) | — | 1.83–4.03 (2.39) | 1.80–4.21 (2.53) |
| Speed of the drifting box (m/s) | — | 3.33 / 3.13 | 3.37 / 3.23 |

The following diagnostics were performed after the outcome was known. Changing any one camera setting failed to reconcile both plate ratios and heights. Fixing the common camera height at 1.5–1.7 m increased the sum of squares by 18–31 and left three of the four plate ratios at 0.81–0.87. Shifting the principal point by 108 pixels changed the ratios by at most 0.02.

The 32 vertical edges accounted for 49% of the sum of squares. In the clips with the largest residuals, their deviations from the fitted vertical were 1.3°–2.5°, compared with about 0.5° implied by an endpoint error of 1 pixel. Removing four vertical edges in the landscape clip RF380 changed the focal length from 1,267 to 1,007 pixels and the mean plate ratios from 0.76 to 0.86 (P1) and from 0.87 to 0.98 (P2). Removing any single group of horizontal edges changed the focal length by at most 2.2%.

In scene P2, although the paired reference frames were 0.03 s apart, the estimated heights were 0.78 and 1.20 m and the horizons differed by 53–93 pixels in the portrait frame. The paired heights were 1.36 and 1.17 m in P1 and 0.97 and 0.88 m in N, and the horizons differed by 10–11 and 3–14 pixels, respectively. Entering plate widths in the first calibration also left an inconsistency. Leaving out each of the four plate readings in turn gave ratios of 0.84–1.12. The plate widths were kept as checks in the revised calibrations.

The diagnosis led to three changes in the second calibration. First, the blur of each vertical and horizontal edge set its reading precision (S6.3). This rule was selected before its effect on the ratios was calculated because the weights could be determined from the image independently of the residuals and the plate measurements. Second, the positions, heights and horizons were linked within each pair (S6.4). Third, the entered camera height was removed. The check against the assumed 1.3–1.7 m range was withdrawn with that assumption. The second calibration used the earlier registration and one focal length for the eight clips. The plate ratios were 0.95 and 0.93 in P1 and 1.01 and 1.01 in P2.

After examining the second calibration, the author read the two horizontal edges of a guardrail beam in RF510 again on another frame chosen by the rule fixed before the new reading (S6.3). The previous edges were 51 pixels long because the beam was only visible near the frame margin. The new blur estimates were 4.2 and 5.7 pixels, compared with 1.6 and 2.6 pixels for the previous edges. The directions changed by 1.1° and 1.5°. Within the second calibration, the new readings changed the 13 lengths by +0.01% to +0.04%, the plate ratios by −0.07% to −0.03%, and the box speeds by +0.01%.

The third calibration used the new registration chosen by viewing the videos (R.1) and estimated focal length separately for each scene. Both decisions preceded the computation of their effects on the checks, but the low P1 ratios from the second calibration were already known. The edge, waterline and repeated-object readings were carried forward except for the two RF510 edges. Readings from nonreference frames were transferred through their source pixels (S6.3). The baseline endpoints and their uncertainties, height and horizontal tolerances of 0.2 and 2.0 m, group tilt tolerance, plate readings and expected range, and camera-position bounds for the check were carried forward. The historical comparisons use the original 38 streaks. The final surface velocities use new readings (S6.7).

The plate agreement establishes consistency with the nominal plate dimension after revision. The original failure and the known low P1 ratios had already informed the analysis, so the final plate comparison is not a blind, independent validation. It addresses the far-side scale (a combination of the aerial baseline length and the horizon). The camera-position check gives indirect evidence about the horizon. Neither check measures the near-side scale, residual lens distortion or the accuracy of registration over the near side.

## R.3 Effect of choosing a different frame registration.

These calculations use the 38 earlier streaks, transferred between registrations before the rereading. The source space–time images had been sampled at equal distances under an earlier calibration. The proportional conversion used in the initial check multiplies the fraction of a line traversed per second by the new line length. This requires the scales to be proportional along the line. Their departure from linearity corresponded to 0.02–0.27 m (0.9%–3.5% of line length). Mapping the two ends under the new calibration changed the 38 velocities by −17.6% to +27.5% relative to proportional conversion (median +0.6%).

To include registration over the full span of a streak, we mapped each point on it back to the pixel coordinates of that frame, applied the candidate registration and projected onto the calibrated water surface (Equation 2). We regressed distance along the inspection line on time. This method used 611 points across the 38 streaks. The root mean square residual was 0.002–0.055 m (median 0.020 m), and the standard error of the slope was at most 8.5% of the velocity (median 1.0%). Relative to the two-end conversion, the individual velocities changed by −8.8% to +14.9% (median +0.2%).

Relative to the main calibration, using the earlier registration changed the 13 lengths by −2.1% to +2.3% and the 13 line medians by −6.7% to +13.4%, with plate ratios of 0.99–1.01. Using rotation with magnification in all eight clips changed the lengths by −2.4% to 0.0% and the velocity medians by −0.2% to +5.5%, with plate ratios of 0.99–1.00. Using the general homography changed the lengths by −3.8% to +0.2% and the velocity medians by −7.6% to +16.0%, with ratios of 1.01–1.05.

With the adopted registration, sharing one focal length across the eight clips changed the 13 velocity medians by −5.1% to +4.5%. Estimating the focal length separately for each clip changed them by −0.9% to +1.6%, with plate ratios of 0.97–1.01. S6.4 and S6.5 give the corresponding effects on length and on the plate ratios.

## R.4 First calibration without the entered height

**Table R3.** First-calibration row from the sensitivity comparison.

| Reading precision | Pairing | Focal length (pixels) | Camera height (m) | Plate ratio, P1 | Plate ratio, P2 | Median velocity (m/s) | Speed of the box (m/s) |
|----------------|------------|----------------------|--------|----------|----------|--------|---------|
| 1 pixel (first calibration without the entered height) | None | 1,263 | 0.90 | 0.747 / 0.690 | 0.951 / 0.714 | 2.23 | 3.18 / 2.95 |

## References

Barath, D., Noskova, J., Ivashechkin, M., & Matas, J. (2020). MAGSAC++, a fast, reliable and accurate robust estimator. In *2020 IEEE/CVF Conference on Computer Vision and Pattern Recognition (CVPR)* (pp. 1301–1309). IEEE. https://doi.org/10.1109/CVPR42600.2020.00138

Edstedt, J., Nordström, D., Zhang, Y., Bökman, G., Astermark, J., Larsson, V., et al. (2025). RoMa v2: Harder better faster denser feature matching. *arXiv*. https://doi.org/10.48550/arXiv.2511.15706

Fischler, M. A., & Bolles, R. C. (1981). Random sample consensus: A paradigm for model fitting with applications to image analysis and automated cartography. *Communications of the ACM*, *24*(6), 381–395. https://doi.org/10.1145/358669.358692

Kouchi, M., & Mochimaru, M. (2006). *AIST/HQL anthropometric database 2003* (Report H18PRO-503) [in Japanese]. National Institute of Advanced Industrial Science and Technology. https://www.airc.aist.go.jp/dhrt/fbodydb/2003_Statistics.pdf

Lowe, D. G. (2004). Distinctive image features from scale-invariant keypoints. *International Journal of Computer Vision*, *60*(2), 91–110. https://doi.org/10.1023/B:VISI.0000029664.99615.94

Lucas, B. D., & Kanade, T. (1981). An iterative image registration technique with an application to stereo vision. In *Proceedings of the 7th International Joint Conference on Artificial Intelligence (IJCAI)* (Vol. 2, pp. 674–679).

Ravi, N., Gabeur, V., Hu, Y.-T., Hu, R., Ryali, C., Ma, T., et al. (2024). SAM 2: Segment anything in images and videos. *arXiv*. https://doi.org/10.48550/arXiv.2408.00714

Shi, J., & Tomasi, C. (1994). Good features to track. In *Proceedings of the IEEE Conference on Computer Vision and Pattern Recognition (CVPR)* (pp. 593–600). IEEE. https://doi.org/10.1109/CVPR.1994.323794

Yang, L., Kang, B., Huang, Z., Zhao, Z., Xu, X., Feng, J., & Zhao, H. (2024). Depth Anything V2. *arXiv*. https://doi.org/10.48550/arXiv.2406.09414
